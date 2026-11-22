import json
import re
from uuid import UUID
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import admin_only, any_authenticated
from app.core.database import get_db
from app.models.pacs import PACSConfig
from app.models.study import Study
from app.models.order import Order
from app.models.audit_log import AuditLog
from app.schemas.auth import UserMe
from app.services.access_control import can_view_order
from app.services.ai_service import encrypt_api_key
from app.services.pacs import config_for, request, validate_url

router = APIRouter(prefix='/pacs', tags=['PACS'])


class PACSInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    dicomweb_url: str = Field(max_length=500)
    auth_type: str = Field(pattern='^(none|basic|bearer)$')
    username: str | None = Field(default=None, max_length=200)
    secret: str | None = Field(default=None, max_length=2000)

    @field_validator('dicomweb_url')
    @classmethod
    def valid_address(cls, value):
        return validate_url(value)


@router.get('/settings')
async def settings(db: AsyncSession = Depends(get_db), user: UserMe = Depends(admin_only)):
    row = await config_for(db)
    return {'name': row.name, 'dicomweb_url': row.dicomweb_url, 'auth_type': row.auth_type,
            'username': row.username, 'has_secret': bool(row.encrypted_secret), 'viewer': 'DWV'}


@router.put('/settings')
async def save_settings(data: PACSInput, db: AsyncSession = Depends(get_db), user: UserMe = Depends(admin_only)):
    row = await db.get(PACSConfig, 1)
    if not row:
        row = PACSConfig(id=1)
        db.add(row)
    changed_credentials = row.auth_type != data.auth_type or row.username != data.username
    changed_host = row.dicomweb_url and urlsplit(row.dicomweb_url).netloc != urlsplit(data.dicomweb_url).netloc
    if data.auth_type == 'basic' and not (data.username or '').strip():
        raise HTTPException(422, 'Укажите имя пользователя PACS')
    if data.auth_type != 'none' and not data.secret and (changed_credentials or changed_host or not row.encrypted_secret):
        raise HTTPException(422, 'Для нового подключения укажите пароль или токен')
    if data.secret and data.auth_type != 'none':
        try:
            row.encrypted_secret = encrypt_api_key(data.secret)
        except ValueError:
            raise HTTPException(503, 'На сервере не настроено шифрование ключей')
    if data.auth_type == 'none':
        row.encrypted_secret = None
    row.name, row.dicomweb_url = data.name, data.dicomweb_url
    row.auth_type, row.username = data.auth_type, data.username
    db.add(AuditLog(entity_type='PACSConfig', action='UPDATE', user_id=user.id,
                    after_json={'name': row.name, 'auth_type': row.auth_type}))
    await db.flush()
    return {'saved': True}


@router.post('/test')
async def test_connection(db: AsyncSession = Depends(get_db), user: UserMe = Depends(admin_only)):
    content, _ = await request(await config_for(db), '/studies', params={'limit': 1})
    try:
        if not isinstance(json.loads(content), list):
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(502, 'Адрес не возвращает DICOMweb JSON. Проверьте корневой URL.')
    return {'available': True}


def uid(value):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)*', value) or len(value) > 64:
        raise HTTPException(422, 'Некорректный DICOM UID')
    return value


async def authorized_study(order_id: UUID, db, user):
    order = await db.get(Order, order_id)
    if not order or not can_view_order(order, user):
        raise HTTPException(404, 'Направление не найдено')
    study = (await db.execute(select(Study).where(Study.order_id == order_id))).scalar_one_or_none()
    study_uid = study.study_instance_uid if study else None
    if not study_uid:
        raise HTTPException(404, 'У направления ещё нет Study Instance UID')
    return uid(study_uid)


async def dicom_json(config, path):
    content, _ = await request(config, path)
    try:
        data = json.loads(content)
        if not isinstance(data, list):
            raise ValueError()
        return data
    except (ValueError, TypeError):
        raise HTTPException(502, 'PACS вернул некорректные метаданные DICOMweb')


def tag(item, key, default=''):
    return (item.get(key, {}).get('Value') or [default])[0]


@router.get('/orders/{order_id}/series')
async def series(order_id: UUID, db: AsyncSession = Depends(get_db), user: UserMe = Depends(any_authenticated)):
    study = await authorized_study(order_id, db, user)
    items = await dicom_json(await config_for(db), f'/studies/{study}/series')
    # Exclude patient names, birth dates and identifiers from the series selector.
    return [{'uid': uid(str(tag(item, '0020000E'))), 'description': tag(item, '0008103E', 'Серия'),
             'number': tag(item, '00200011'), 'modality': tag(item, '00080060'),
             'instances': tag(item, '00201209', 0)} for item in items]


@router.get('/orders/{order_id}/series/{series_uid}/instances')
async def instances(order_id: UUID, series_uid: str, db: AsyncSession = Depends(get_db), user: UserMe = Depends(any_authenticated)):
    study = await authorized_study(order_id, db, user)
    items = await dicom_json(await config_for(db), f'/studies/{study}/series/{uid(series_uid)}/instances')
    if len(items) > 10000:
        raise HTTPException(422, 'Серия слишком велика для браузерного просмотра')
    return [{'uid': uid(str(tag(item, '00080018')))} for item in items]


@router.get('/orders/{order_id}/series/{series_uid}/instances/{instance_uid}/file')
async def instance_file(order_id: UUID, series_uid: str, instance_uid: str, db: AsyncSession = Depends(get_db), user: UserMe = Depends(any_authenticated)):
    study = await authorized_study(order_id, db, user)
    content, media_type = await request(await config_for(db),
        f'/studies/{study}/series/{uid(series_uid)}/instances/{uid(instance_uid)}',
        accept='multipart/related; type="application/dicom"; transfer-syntax=*', maximum=64 * 1024 * 1024)
    if 'application/dicom' not in media_type.lower() and 'multipart/related' not in media_type.lower():
        raise HTTPException(502, 'PACS не вернул DICOM-файл')
    return Response(content, headers={'Content-Type': media_type, 'Cache-Control': 'no-store'})
