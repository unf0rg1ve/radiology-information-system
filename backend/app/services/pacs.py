"""DICOMweb transport. PACS credentials stay on the server; redirects are never followed."""
import ipaddress
from urllib.parse import urlsplit
import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.models.pacs import PACSConfig
from app.services.ai_service import _decrypt_api_key


def validate_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('Укажите HTTP(S) DICOMweb URL без пароля, параметров и фрагмента')
    if parts.hostname.lower() in {'metadata.google.internal', 'instance-data'}:
        raise ValueError('Служебные адреса инфраструктуры запрещены')
    try:
        address = ipaddress.ip_address(parts.hostname)
    except ValueError:
        address = None
    if address and (address.is_link_local or address.is_multicast or address.is_unspecified):
        raise ValueError('Служебные адреса инфраструктуры запрещены')
    # Private/loopback addresses are intentional: a self-hosted PACS commonly lives on the LAN.
    return value.strip().rstrip('/')


async def config_for(db: AsyncSession):
    row = await db.get(PACSConfig, 1)
    if row:
        return row
    return PACSConfig(id=1, name='Orthanc (Docker)', dicomweb_url=get_settings().ORTHANC_URL.rstrip('/') + '/dicom-web', auth_type='none')


async def request(config: PACSConfig, path: str, *, accept: str = 'application/dicom+json', params=None, maximum=8 * 1024 * 1024):
    headers = {'Accept': accept}
    auth = None
    if config.auth_type != 'none':
        try:
            secret = _decrypt_api_key(config.encrypted_secret)
        except ValueError:
            raise HTTPException(503, 'Не удалось расшифровать реквизиты PACS')
        if not secret:
            raise HTTPException(503, 'Не задан пароль или токен PACS')
        if config.auth_type == 'basic':
            auth = (config.username or '', secret)
        else:
            headers['Authorization'] = f'Bearer {secret}'
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            async with client.stream('GET', config.dicomweb_url + path, headers=headers, auth=auth, params=params) as response:
                if response.status_code in (401, 403):
                    raise HTTPException(502, 'PACS отклонил авторизацию. Проверьте пароль или токен.')
                if response.status_code == 404:
                    raise HTTPException(404, 'Данные не найдены в PACS')
                if response.status_code >= 300:
                    raise HTTPException(502, f'PACS вернул HTTP {response.status_code}')
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > maximum:
                        raise HTTPException(502, 'Ответ PACS превышает допустимый размер')
                return bytes(content), response.headers.get('content-type', 'application/octet-stream')
    except httpx.RequestError:
        raise HTTPException(503, 'PACS недоступен. Проверьте адрес, сеть и сертификат TLS.')
