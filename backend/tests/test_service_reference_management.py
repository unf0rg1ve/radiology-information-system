from datetime import date
from uuid import UUID
import pytest

from app.models.order import Order
from app.models.patient import Patient
from app.models.service import Service


@pytest.mark.asyncio
async def test_admin_can_create_and_edit_local_service_without_mutating_catalog(client, test_db, auth_headers):
        created = await client.post("/api/refs/services", headers=auth_headers, json={
        "code_gombp": "LOCAL-CT-1",
        "name_ru": "КТ центра",
        "modality": "CT",
        "duration_min": 25,
        "tariff_paid": 12000,
        })
        assert created.status_code == 200, created.text
        service_id = created.json()["id"]
        patient = Patient(iin="010101300028", last_name="Тест", first_name="Услуга",
                      birth_date=date(2001, 1, 1), gender="M")
        test_db.add(patient)
        await test_db.flush()
        order = Order(accession_number="LOCAL-OLD", patient_id=patient.id,
                  service_id=service_id, modality="CT")
        test_db.add(order)
        await test_db.flush()

        updated = await client.put(f"/api/refs/services/{service_id}", headers=auth_headers, json={
        "name_ru": "КТ грудной клетки — центр",
        "body_part": "Грудная клетка",
        "tariff_paid": 15000,
        })
        assert updated.status_code == 200, updated.text
        assert updated.json()["id"] != service_id
        assert updated.json()["name_ru"] == "КТ грудной клетки — центр"
        assert updated.json()["body_part"] == "Грудная клетка"
        assert float(updated.json()["tariff_paid"]) == 15000
        old_service = await test_db.get(Service, UUID(service_id))
        assert str(order.service_id) == service_id
        assert old_service.name_ru == "КТ центра" and old_service.is_active is False

        refused = await client.put(f"/api/refs/services/{service_id}", headers=auth_headers,
                               json={"duration_min": 0})
        assert refused.status_code == 422



@pytest.mark.asyncio
async def test_customizing_catalog_service_preserves_original_for_old_orders(client, test_db, auth_headers):
        source = Service(code_gombp="TEST-CATALOG-1", name_ru="Официальное название", modality="CT",
                     body_part="Голова", diagnosis_codes=[], duration_min=20,
                     catalog_key="test:customize:1", tariff_reference={"match_status": "published_match"})
        patient = Patient(iin="010101300027", last_name="Тест", first_name="История",
                      birth_date=date(2001, 1, 1), gender="M")
        test_db.add_all([source, patient])
        await test_db.flush()
        order = Order(accession_number="CUSTOM-OLD", patient_id=patient.id,
                  service_id=source.id, modality="CT")
        test_db.add(order)
        await test_db.flush()

        response = await client.post(f"/api/refs/services/{source.id}/customize", headers=auth_headers)
        assert response.status_code == 200, response.text
        local = response.json()
        assert local["legacy_service_id"] == str(source.id)
        assert local["catalog_key"] is None and local["tariff_reference"] is None
        assert source.is_active is False
        assert str(order.service_id) == str(source.id) and source.name_ru == "Официальное название"

        blocked = await client.put(f"/api/refs/services/{source.id}", headers=auth_headers,
                               json={"name_ru": "Подмена источника"})
        assert blocked.status_code == 409
