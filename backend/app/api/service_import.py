from datetime import date
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import admin_only
from app.core.database import get_db
from app.models.audit_log import AuditLog
from app.models.service import Service
from app.schemas.auth import UserMe
from app.services.service_import import parse_workbook, template_bytes

router = APIRouter(prefix='/refs/service-import', tags=['References'])


@router.get('/template')
async def download_template(current_user: UserMe = Depends(admin_only)):
    return Response(template_bytes(), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="service-import-template.xlsx"'})


@router.post('')
async def import_services(file: UploadFile = File(...), apply: bool = Form(False),
                          update_existing: bool = Form(False),
                          db: AsyncSession = Depends(get_db), user: UserMe = Depends(admin_only)):
    if not (file.filename or '').lower().endswith('.xlsx'):
        raise HTTPException(422, 'Поддерживается только XLSX')
    content = await file.read(10 * 1024 * 1024 + 1)
    try:
        rows, errors = parse_workbook(content)
    except Exception as exc:
        raise HTTPException(422, str(exc) if isinstance(exc, ValueError) else 'Не удалось прочитать XLSX') from exc
    # Serialize imports, including previews, to avoid duplicate creations by concurrent administrators.
    await db.execute(text('SELECT pg_advisory_xact_lock(621901)'))
    existing = (await db.execute(select(Service).where(Service.is_active.is_(True)))).scalars().all()
    index = {}
    for item in existing:
        index.setdefault((item.code_gombp, item.modality), []).append(item)
    preview, additions, updates, skipped = [], 0, 0, 0
    for row in rows:
        values = row['values']
        matches = index.get((values['code_gombp'], values['modality']), [])
        if len(matches) > 1:
            errors.append({'source': row['source'], 'message': 'Несколько активных услуг с этим кодом и модальностью. Устраните неоднозначность.'})
            continue
        source = matches[0] if matches else None
        changed = source and (any(getattr(source, k) != v for k, v in values.items()) or
                              bool(row.get('metadata') and source.import_metadata != row['metadata']))
        action = 'create' if not source else 'update' if changed and update_existing else 'skip'
        additions += action == 'create'
        updates += action == 'update'
        skipped += action == 'skip'
        preview.append({**row, 'action': action})
    if apply and errors:
        raise HTTPException(422, 'Импорт отменён: исправьте все ошибки документа. Ничего не записано.')
    if apply:
        for row in preview:
            if row['action'] == 'skip':
                continue
            values = row['values']
            source = (index.get((values['code_gombp'], values['modality'])) or [None])[0]
            if source:
                # Always version imports: existing orders keep their names/prices and imported evidence.
                source.is_active = False
                previous = {k: getattr(source, k) for k in (
                    'code_gombp', 'code_osms', 'name_ru', 'name_kz', 'modality', 'body_part',
                    'diagnosis_codes', 'tariff_gombp', 'tariff_osms', 'tariff_paid', 'duration_min', 'contrast_agent')}
                values = {**previous, **values, 'legacy_service_id': source.legacy_service_id or source.id,
                          'version': source.version + 1, 'tariff_reference': source.tariff_reference}
            item = Service(**values, valid_from=date.today(),
                           import_metadata=row.get('metadata') or (source.import_metadata if source else None))
            db.add(item)
            await db.flush()
            db.add(AuditLog(entity_type='Service', entity_id=item.id, action='XLSX_IMPORT', user_id=user.id,
                            after_json={'source_service_id': str(source.id) if source else None, 'code': item.code_gombp}))
    return {'rows': preview, 'errors': errors, 'create': additions, 'update': updates, 'skip': skipped, 'applied': apply}
