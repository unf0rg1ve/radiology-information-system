"""Referral fields must use the same explicit service settings in UI and API."""
import json
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.auth.jwt import create_access_token
from app.models.audit_log import AuditLog
from app.models.diagnosis_icd import DiagnosisICD
from app.models.patient import Patient
from app.models.service import Service
from scripts.seed_refs import seed_referral_settings


@pytest.mark.asyncio
async def test_service_filter_and_order_validation(client, test_db, auth_headers):
    chest = Service(code_gombp="TEST-CHEST", name_ru="КТ грудной клетки", modality="CT",
                    body_part="Грудная клетка", diagnosis_codes=["J18.9"])
    custom = Service(code_gombp="TEST-CUSTOM", name_ru="Новая услуга", modality="US")
    lung = DiagnosisICD(code="J18.9", name_ru="Пневмония", is_leaf=True)
    brain = DiagnosisICD(code="R51", name_ru="Головная боль", is_leaf=True)
    patient = Patient(iin="010101300014", last_name="Тест", first_name="Направление",
                      birth_date=date(2001, 1, 1), gender="M")
    test_db.add_all([chest, custom, lung, brain, patient])
    await test_db.flush()

    # The reference UI shows stored metadata, not invented/current dates.
    services = await client.get("/api/refs/services", headers=auth_headers, params={"modality": "CT"})
    assert services.status_code == 200
    row = next(item for item in services.json() if item["id"] == str(chest.id))
    assert row["valid_from"] == "2020-07-01" and row["valid_to"] is None
    assert row["version"] == 1

    filtered = await client.get("/api/refs/icd10", headers=auth_headers, params={"service_id": str(chest.id)})
    assert filtered.status_code == 200
    assert [row["code"] for row in filtered.json()] == ["J18.9"]
    for params in ({"service_id": str(chest.id), "q": "R51"}, {"service_id": str(custom.id)}):
        response = await client.get("/api/refs/icd10", headers=auth_headers, params=params)
        assert response.status_code == 200 and response.json() == []
    assert (await client.get("/api/refs/icd10", headers=auth_headers,
                             params={"service_id": str(uuid4())})).status_code == 404
    assert {row["code"] for row in (await client.get("/api/refs/icd10", headers=auth_headers)).json()} >= {"R51", "J18.9"}

    payload = {"patient_id": str(patient.id), "service_id": str(chest.id), "modality": "MR",
               "diagnosis_icd_id": str(lung.id)}
    for invalid in ({"body_part": "Головной мозг"}, {"diagnosis_icd_id": str(brain.id)},
                    {"diagnosis_icd_id": str(uuid4())}):
        response = await client.post("/api/orders", headers=auth_headers, json={**payload, **invalid})
        assert response.status_code == 422, response.text
    response = await client.post("/api/orders", headers=auth_headers, json=payload)
    assert response.status_code == 200, response.text
    order = response.json()
    assert order["body_part"] == "Грудная клетка" and order["modality"] == "CT"
    for invalid in ({"body_part": "Головной мозг"}, {"diagnosis_icd_id": str(brain.id)}):
        response = await client.put(f"/api/orders/{order['id']}", headers=auth_headers, json=invalid)
        assert response.status_code == 422, response.text
    response = await client.put(f"/api/orders/{order['id']}", headers=auth_headers,
                                json={"diagnosis_icd_id": None, "body_part": None})
    assert response.status_code == 200, response.text
    assert response.json()["diagnosis_icd_id"] is None
    assert response.json()["body_part"] == "Грудная клетка"

    # An unconfigured custom service never falls back to every diagnosis.
    response = await client.post("/api/orders", headers=auth_headers,
                                 json={**payload, "service_id": str(custom.id)})
    assert response.status_code == 422
    response = await client.post("/api/orders", headers=auth_headers,
                                 json={**payload, "service_id": str(custom.id),
                                       "diagnosis_icd_id": None, "body_part": "Уточнённая область"})
    assert response.status_code == 200
    assert response.json()["body_part"] == "Уточнённая область"


@pytest.mark.asyncio
async def test_edit_service_settings_validates_codes_and_audits(client, test_db, auth_headers, test_registrar):
    service = Service(code_gombp="TEST-SETTINGS", name_ru="Услуга", modality="CT")
    test_db.add_all([service, DiagnosisICD(code="R51", name_ru="Головная боль", is_leaf=True),
                     DiagnosisICD(code="J18", name_ru="Категория", is_leaf=False)])
    await test_db.flush()
    path = f"/api/refs/services/{service.id}/referral-settings"
    body = {"body_part": "Головной мозг", "diagnosis_codes": ["R51", "R51"]}
    token = create_access_token(str(test_registrar.id), test_registrar.login, test_registrar.role,
                                test_registrar.first_name, test_registrar.last_name)
    assert (await client.put(path, headers={"Authorization": f"Bearer {token}"}, json=body)).status_code == 403
    for invalid in ({"diagnosis_codes": ["J18"]}, {"diagnosis_codes": ["X99.999"]},
                    {"diagnosis_codes": ["R51*"]}, {"body_part": "   "}):
        assert (await client.put(path, headers=auth_headers, json={**body, **invalid})).status_code == 422
    response = await client.put(path, headers=auth_headers, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["diagnosis_codes"] == ["R51"]
    audit = (await test_db.execute(select(AuditLog).where(
        AuditLog.entity_id == service.id, AuditLog.action == "REFERRAL_SETTINGS"
    ))).scalar_one()
    assert audit.before_json["diagnosis_codes"] is None
    assert audit.after_json["diagnosis_codes"] == ["R51"]
    assert (await client.get("/api/refs/icd10", headers=auth_headers,
                            params={"service_id": str(service.id)})).json()[0]["code"] == "R51"


@pytest.mark.asyncio
async def test_demo_seed_covers_services_and_preserves_manual_settings(test_db):
    # These are synthetic reference data, never patient records.
    docs = Path(__file__).resolve().parents[2] / "docs"
    defaults = json.loads((docs / "service-referral-demo.json").read_text(encoding="utf-8"))
    catalog = json.loads((docs / "icd10-radiology.json").read_text(encoding="utf-8"))
    test_db.add_all([DiagnosisICD(**row) for row in catalog])
    services = [Service(code_gombp=row["code_gombp"], name_ru=row["name_ru"], modality="CT")
                for row in defaults["services"]]
    custom = Service(code_gombp="CUSTOM", name_ru="Новая услуга", modality="US")
    test_db.add_all([*services, custom])
    await test_db.flush()
    await seed_referral_settings(test_db)
    assert len(services) == 22
    assert all(service.body_part and service.diagnosis_codes for service in services)
    services[0].body_part = "Область после ручной настройки"
    services[0].diagnosis_codes = []
    await test_db.flush()
    await seed_referral_settings(test_db)
    assert services[0].body_part == "Область после ручной настройки"
    assert services[0].diagnosis_codes == []
    assert custom.body_part is None and custom.diagnosis_codes is None
