"""Catalogue import is repeatable, preserves references and never approves research prices."""
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.order import Order
from app.models.patient import Patient
from app.models.protocol_template import ProtocolTemplate
from app.models.service import Service
from scripts.import_service_catalog import CATALOG, import_catalog, load_catalog, money


def test_catalog_sources_and_statuses():
    rows, settings = load_catalog()
    assert len(rows) == len({row["code_gombp"] for row in rows}) == 176
    counts = Counter(row["tariff_reference"]["match_status"] for row in rows)
    assert counts == {"name_match": 53, "published_match": 36, "proposed_match": 39,
                      "protocol_review": 36, "legacy_or_undated": 5, "not_found": 7}
    for row in rows:
        assert row["tariff_gombp"] is row["tariff_osms"] is row["tariff_paid"] is None
        assert row["catalog_key"] == f"{CATALOG}:{row['code_gombp']}"
        assert row["tariff_reference"]["effective_date_verified"] is False
        assert row["duration_min"] > 0
    assert settings["body_parts"]["C03.003.006"] == "Грудная клетка и средостение"
    for value in ("NaN", "Infinity", "-1", "0", "1.001"):
        with pytest.raises(ValueError):
            money(value)


@pytest.mark.asyncio
async def test_import_preserves_legacy_and_manual_edits(client, test_db, auth_headers):
    legacy = Service(code_gombp="A06.20.001", name_ru="КТ головного мозга без контраста",
                     modality="CT", body_part="Головной мозг", diagnosis_codes=[],
                     duration_min=27, tariff_paid=12345)
    custom = Service(code_gombp="CUSTOM", name_ru="Локальная услуга", modality="US")
    patient = Patient(iin="010101300014", last_name="Тест", first_name="Каталог",
                      birth_date=date(2001, 1, 1), gender="M")
    test_db.add_all([legacy, custom, patient])
    await test_db.flush()
    template = ProtocolTemplate(name_ru="Сохранённый шаблон", modality="CT", service_id=legacy.id)
    order = Order(accession_number="CATALOG-OLD", patient_id=patient.id, service_id=legacy.id, modality="CT")
    test_db.add_all([template, order])
    await test_db.flush()
    result = await import_catalog(test_db)
    assert result == {"created": 176, "archived": 1, "preserved": 0}
    assert legacy.is_active is False and legacy.tariff_paid == Decimal("12345")
    assert order.service_id == template.service_id == legacy.id and custom.is_active
    rows = (await test_db.execute(select(Service).where(Service.catalog_key.is_not(None)))).scalars().all()
    brain = next(row for row in rows if row.code_gombp == "C03.001.006")
    assert brain.legacy_service_id == legacy.id and brain.diagnosis_codes == [] and brain.duration_min == 27
    templates = (await client.get("/api/refs/protocol-templates", headers=auth_headers,
                                   params={"service_id": str(brain.id)})).json()
    assert [row["id"] for row in templates] == [str(template.id)]
    active = (await client.get("/api/refs/services", headers=auth_headers)).json()
    assert len(active) == 177 and str(legacy.id) not in {row["id"] for row in active}
    assert all(row["tariff_paid"] is None for row in active if row["catalog_key"])
    all_rows = (await client.get("/api/refs/services", headers=auth_headers,
                                params={"include_inactive": True})).json()
    assert len(all_rows) == 178
    assert (await client.get(f"/api/refs/services/{legacy.id}", headers=auth_headers)).status_code == 200
    # A changed local setting is never overwritten by a restart/import.
    brain.body_part = "Настроено вручную"
    brain.tariff_paid = Decimal("500.00")
    brain.is_active = False
    original_id = brain.id
    await test_db.flush()
    assert await import_catalog(test_db) == {"created": 0, "archived": 0, "preserved": 176}
    assert brain.id == original_id and brain.body_part == "Настроено вручную"
    assert brain.tariff_paid == Decimal("500.00") and brain.is_active is False
    contrast = next(row for row in rows if row.code_gombp == "C03.011.006")
    payload = {"patient_id": str(patient.id), "service_id": str(contrast.id), "modality": "MR", "contrast_agent": False}
    created = await client.post("/api/orders", headers=auth_headers, json=payload)
    assert created.status_code == 200, created.text
    assert created.json()["contrast_agent"] is True and created.json()["modality"] == "CT"
    updated = await client.put(f"/api/orders/{created.json()['id']}", headers=auth_headers, json={"contrast_agent": False})
    assert updated.json()["contrast_agent"] is True
    refused = await client.post("/api/orders", headers=auth_headers, json={**payload, "body_part": "Грудная клетка"})
    assert refused.status_code == 422


@pytest.mark.asyncio
async def test_conflict_is_rejected_before_any_write(test_db):
    custom = Service(code_gombp="C03.001.006", name_ru="Ручная настройка", modality="CT")
    test_db.add(custom)
    await test_db.flush()
    with pytest.raises(ValueError, match="Existing unrecognized code"):
        await import_catalog(test_db)
    assert (await test_db.execute(select(Service).where(Service.catalog_key.is_not(None)))).scalars().all() == []
    assert custom.is_active and custom.name_ru == "Ручная настройка"
