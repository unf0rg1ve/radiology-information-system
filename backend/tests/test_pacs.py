from datetime import date
from unittest.mock import AsyncMock
import pytest
from app.services.pacs import validate_url
from app.models.patient import Patient
from app.models.order import Order
from app.models.study import Study
from app.models.service import Service


def test_pacs_urls_only_allow_explicit_http_targets():
    assert validate_url('http://orthanc:8042/dicom-web/') == 'http://orthanc:8042/dicom-web'
    for value in ('file:///etc/passwd', 'http://user:pass@host', 'http://169.254.169.254', 'http://host/path?token=secret'):
        with pytest.raises(ValueError): validate_url(value)


@pytest.mark.asyncio
async def test_series_authorization_and_transport_are_separate(client, test_db, auth_headers, test_registrar, monkeypatch):
    from app.api import pacs
    mocked = AsyncMock(return_value=[{'0020000E': {'Value': ['1.2.3.4']}, '0008103E': {'Value': ['CT test']}}])
    monkeypatch.setattr(pacs, 'dicom_json', mocked)
    patient = Patient(iin='010101300077', last_name='Тест', first_name='PACS', birth_date=date(2001, 1, 1), gender='M')
    test_db.add(patient); await test_db.flush()
    service = Service(code_gombp='PACS-SERVICE', name_ru='CT test', modality='CT')
    test_db.add(service); await test_db.flush()
    order = Order(accession_number='PACS-TEST', patient_id=patient.id, service_id=service.id, modality='CT')
    test_db.add(order); await test_db.flush()
    test_db.add(Study(order_id=order.id, study_instance_uid='1.2.3')); await test_db.flush()
    assert (await client.get(f'/api/pacs/orders/{order.id}/series')).status_code == 401
    response = await client.get(f'/api/pacs/orders/{order.id}/series', headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()[0]['uid'] == '1.2.3.4'
    assert mocked.call_args.args[1] == '/studies/1.2.3/series'
    bad = await client.get(f'/api/pacs/orders/{order.id}/series/not-a-uid/instances', headers=auth_headers)
    assert bad.status_code == 422
    from app.auth.jwt import create_access_token
    token = create_access_token(str(test_registrar.id), test_registrar.login, 'REFERRER', '', '')
    denied = await client.get(f'/api/pacs/orders/{order.id}/series', headers={'Authorization': 'Bearer ' + token})
    assert denied.status_code == 404
    assert mocked.await_count == 1
    denied_settings = await client.get('/api/pacs/settings', headers={'Authorization': 'Bearer ' + token})
    assert denied_settings.status_code == 403


@pytest.mark.asyncio
async def test_pacs_secret_is_encrypted_and_not_returned(client, test_db, auth_headers, monkeypatch):
    from cryptography.fernet import Fernet
    from app.core.config import get_settings
    from app.models.pacs import PACSConfig
    monkeypatch.setattr(get_settings(), 'AI_ENCRYPTION_KEY', Fernet.generate_key().decode())
    settings = {'name': 'Test PACS', 'dicomweb_url': 'https://pacs.example/dicomweb',
                'auth_type': 'basic', 'username': 'user', 'secret': 'test-password'}
    response = await client.put('/api/pacs/settings', headers=auth_headers, json=settings)
    assert response.status_code == 200, response.text
    row = await test_db.get(PACSConfig, 1)
    assert row.encrypted_secret and 'test-password' not in row.encrypted_secret
    response = await client.get('/api/pacs/settings', headers=auth_headers)
    assert response.json()['has_secret'] and 'test-password' not in response.text
    settings.update({'secret': None, 'dicomweb_url': 'https://other.example/dicomweb'})
    assert (await client.put('/api/pacs/settings', headers=auth_headers, json=settings)).status_code == 422
