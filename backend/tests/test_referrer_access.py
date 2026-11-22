from datetime import date, timedelta

import pytest

from app.auth.jwt import create_access_token
from app.auth.password import hash_password
from app.models.order import Order, OrderStatus
from app.models.appointment import Appointment
from app.models.device import Device
from app.models.patient import Patient
from app.models.report import Report
from app.models.service import Service
from app.models.study import Study
from app.models.user import User
from app.core.utils import utc_now


@pytest.mark.asyncio
async def test_referrer_is_limited_to_assigned_patients_orders_and_reports(
    client, test_db, monkeypatch, test_admin
):
    from app.auth import jwt as jwt_module

    monkeypatch.setattr(jwt_module.settings, "SECRET_KEY", "test-secret-key-for-jwt")
    referrer = User(
        login="scope_referrer",
        password_hash=hash_password("test123"),
        role="REFERRER",
        last_name="Врач",
        first_name="Свой",
        is_active=True,
    )
    other_referrer = User(
        login="scope_other_referrer",
        password_hash=hash_password("test123"),
        role="REFERRER",
        last_name="Врач",
        first_name="Другой",
        is_active=True,
    )
    service = Service(
        code_gombp="SCOPE-01",
        name_ru="КТ",
        modality="CT",
        duration_min=20,
        valid_from=date(2020, 1, 1),
    )
    device = Device(name="Scope CT", modality_type="CT", ae_title="SCOPE_CT_01", status="ACTIVE")
    own_patient = Patient(
        iin="900101300011",
        last_name="Свой",
        first_name="Пациент",
        birth_date=date(1990, 1, 1),
        gender="M",
    )
    other_patient = Patient(
        iin="900101300012",
        last_name="Чужой",
        first_name="Пациент",
        birth_date=date(1990, 1, 1),
        gender="F",
        created_by=test_admin.id,
    )
    test_db.add_all([referrer, other_referrer, service, device, own_patient, other_patient])
    await test_db.flush()

    own_order = Order(
        accession_number="SCOPE-OWN-01",
        patient_id=own_patient.id,
        service_id=service.id,
        modality="CT",
        status=OrderStatus.ISSUED,
        referring_physician_id=referrer.id,
    )
    foreign_order = Order(
        accession_number="SCOPE-FRG-001",
        patient_id=other_patient.id,
        service_id=service.id,
        modality="CT",
        status=OrderStatus.ISSUED,
        referring_physician_id=other_referrer.id,
    )
    unassigned_order = Order(
        accession_number="SCOPE-UNAS-001",
        patient_id=other_patient.id,
        service_id=service.id,
        modality="CT",
        status=OrderStatus.ISSUED,
        created_by=test_admin.id,
    )
    test_db.add_all([own_order, foreign_order, unassigned_order])
    await test_db.flush()
    slot_start = (utc_now() + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
    test_db.add_all([
        Appointment(
            order_id=foreign_order.id,
            device_id=device.id,
            slot_start=slot_start,
            slot_end=slot_start + timedelta(minutes=20),
        ),
        Study(
            order_id=foreign_order.id,
            study_instance_uid="1.2.3.4.5.scope-foreign",
            orthanc_study_id="scope-foreign-orthanc",
        ),
    ])
    await test_db.flush()
    own_report = Report(
        order_id=own_order.id,
        radiologist_id=test_admin.id,
        description_text="Описание",
        conclusion_text="Заключение",
        status="ISSUED",
    )
    foreign_report = Report(
        order_id=foreign_order.id,
        radiologist_id=test_admin.id,
        description_text="Описание",
        conclusion_text="Заключение",
        status="ISSUED",
    )
    test_db.add_all([own_report, foreign_report])
    await test_db.flush()

    token = create_access_token(
        str(referrer.id), referrer.login, referrer.role, referrer.first_name, referrer.last_name
    )
    headers = {"Authorization": f"Bearer {token}"}

    orders = await client.get("/api/orders", headers=headers)
    assert orders.status_code == 200
    assert {row["id"] for row in orders.json()} == {str(own_order.id)}

    patients = await client.get("/api/patients", headers=headers)
    assert patients.status_code == 200
    patient_rows = {row["id"]: row for row in patients.json()}
    assert set(patient_rows) == {str(own_patient.id), str(other_patient.id)}
    # Shared registry visibility must not expose someone else's latest-order status.
    assert patient_rows[str(other_patient.id)]["last_order_status"] is None

    assert (await client.get(f"/api/patients/{other_patient.id}", headers=headers)).status_code == 404
    assert (await client.get(f"/api/patients/{other_patient.id}/history", headers=headers)).status_code == 404
    assert (await client.get(f"/api/orders/{foreign_order.id}", headers=headers)).status_code == 404
    assert (await client.get(f"/api/orders/{unassigned_order.id}/history", headers=headers)).status_code == 404
    slots = await client.get(
        "/api/schedule/slots",
        params={"device_id": str(device.id), "date": slot_start.date().isoformat()},
        headers=headers,
    )
    foreign_slot = next(row for row in slots.json()["slots"] if row["occupied"])
    assert foreign_slot["appointment"]["is_visible"] is False
    assert foreign_slot["appointment"]["patient_name"] is None
    assert foreign_slot["appointment"]["accession_number"] is None
    assert foreign_slot["appointment"]["id"] is None
    assert (await client.get(
        "/api/dicom/viewer-url/1.2.3.4.5.scope-foreign", headers=headers
    )).status_code == 404
    assert (await client.put(
        f"/api/patients/{other_patient.id}",
        headers=headers,
        json={"phone": "+77000000000"},
    )).status_code == 404
    own_referral = await client.post(
        "/api/orders",
        headers=headers,
        json={
            "patient_id": str(other_patient.id),
            "service_id": str(service.id),
            "modality": "CT",
        },
    )
    assert own_referral.status_code == 200, own_referral.text
    assert own_referral.json()["referring_physician_id"] == str(referrer.id)

    reports = await client.get("/api/reports", headers=headers)
    assert reports.status_code == 200
    assert {row["id"] for row in reports.json()} == {str(own_report.id)}
    assert (await client.get(f"/api/reports/{foreign_report.id}", headers=headers)).status_code == 403


@pytest.mark.asyncio
async def test_referrer_order_creation_assigns_current_referrer(client, test_db, monkeypatch):
    from app.auth import jwt as jwt_module

    monkeypatch.setattr(jwt_module.settings, "SECRET_KEY", "test-secret-key-for-jwt")
    referrer = User(
        login="create_referrer",
        password_hash=hash_password("test123"),
        role="REFERRER",
        last_name="Врач",
        first_name="Создатель",
        is_active=True,
    )
    other_referrer = User(
        login="create_other_referrer",
        password_hash=hash_password("test123"),
        role="REFERRER",
        last_name="Врач",
        first_name="Иной",
        is_active=True,
    )
    service = Service(
        code_gombp="SCOPE-02",
        name_ru="КТ",
        modality="CT",
        duration_min=20,
        valid_from=date(2020, 1, 1),
    )
    patient = Patient(
        iin="900101300013",
        last_name="Новый",
        first_name="Пациент",
        birth_date=date(1990, 1, 1),
        gender="M",
        created_by=referrer.id,
    )
    test_db.add_all([referrer, other_referrer, service])
    await test_db.flush()
    patient.created_by = referrer.id
    test_db.add(patient)
    await test_db.flush()
    token = create_access_token(
        str(referrer.id), referrer.login, referrer.role, referrer.first_name, referrer.last_name
    )

    response = await client.post(
        "/api/orders",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "patient_id": str(patient.id),
            "service_id": str(service.id),
            "modality": "CT",
            "referring_physician_id": str(other_referrer.id),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["referring_physician_id"] == str(referrer.id)
