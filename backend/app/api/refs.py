from uuid import UUID
from datetime import date
from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File
from fastapi.responses import Response
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.auth.rbac import any_authenticated, admin_only
from app.schemas.auth import UserMe
from app.schemas.service import ServiceResponse, ServiceCreate, ServiceUpdate, ServiceReferralSettings
from app.schemas.device import DeviceResponse, DeviceCreate, DeviceUpdate
from app.schemas.diagnosis_icd import DiagnosisICDResponse
from app.schemas.protocol_template import ProtocolTemplateResponse, ProtocolTemplateCreate, ProtocolTemplateUpdate
from app.models.service import Service
from app.models.order import Order
from app.models.device import Device
from app.models.diagnosis_icd import DiagnosisICD
from app.models.protocol_template import ProtocolTemplate
from app.schemas.organization import OrganizationUpdate
from app.models.organization import Organization
from app.models.audit_log import AuditLog

router = APIRouter(prefix="/refs", tags=["References"])


# === Services (Tariff) ===
@router.get("/services", response_model=list[ServiceResponse])
async def list_services(
    modality: str = Query(None),
    search: str = Query(None),
    include_inactive: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    query = select(Service)
    if not include_inactive:
        query = query.where(Service.is_active == True)
    if modality:
        query = query.where(Service.modality == modality)
    if search:
        query = query.where(
            func.lower(Service.name_ru).contains(search.lower()) |
            func.lower(Service.code_gombp).contains(search.lower())
        )
    result = await db.execute(query.order_by(Service.code_gombp, Service.name_ru))
    return result.scalars().all()


@router.get("/services/{service_id}", response_model=ServiceResponse)
async def get_service(
    service_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Услуга не найдена")
    return service


@router.post("/services", response_model=ServiceResponse)
async def create_service(
    data: ServiceCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    await _validate_service_diagnosis_codes(db, data.diagnosis_codes or [])
    service = Service(**data.model_dump())
    db.add(service)
    await db.flush()
    await db.refresh(service)
    db.add(AuditLog(entity_type="Service", entity_id=service.id, action="CREATE",
                    user_id=current_user.id,
                    after_json={"code_gombp": service.code_gombp, "name_ru": service.name_ru,
                                "modality": service.modality, "local": True}))
    await db.flush()
    return service


async def _validate_service_diagnosis_codes(db: AsyncSession, codes: list[str]) -> None:
    known_codes = set((await db.execute(
        select(DiagnosisICD.code).where(
            DiagnosisICD.code.in_(codes), DiagnosisICD.is_leaf == True,
        )
    )).scalars()) if codes else set()
    if set(codes) - known_codes:
        raise HTTPException(status_code=422, detail="Можно привязать только существующие конечные коды МКБ-10")


@router.post("/services/{service_id}/customize", response_model=ServiceResponse)
async def customize_catalog_service(
    service_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    source = await db.get(Service, service_id)
    if not source:
        raise HTTPException(status_code=404, detail="Услуга не найдена")
    if not source.catalog_key:
        raise HTTPException(status_code=409, detail="Настроить копию можно только для импортированной услуги")
    existing = await db.execute(select(Service).where(
        Service.legacy_service_id == source.id, Service.is_active == True,
    ))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Для этой услуги уже создана активная версия центра")

    custom = Service(
        code_gombp=source.code_gombp, code_osms=source.code_osms,
        name_ru=source.name_ru, name_kz=source.name_kz, modality=source.modality,
        body_part=source.body_part, diagnosis_codes=list(source.diagnosis_codes or []),
        tariff_gombp=source.tariff_gombp, tariff_osms=source.tariff_osms,
        tariff_paid=source.tariff_paid, duration_min=source.duration_min,
        contrast_agent=source.contrast_agent, valid_from=source.valid_from,
        valid_to=source.valid_to, version=source.version, is_active=True,
        legacy_service_id=source.id,
    )
    source.is_active = False
    db.add(custom)
    await db.flush()
    await db.refresh(custom)
    db.add_all([
        AuditLog(entity_type="Service", entity_id=source.id, action="CUSTOMIZE_ARCHIVE",
                 user_id=current_user.id, before_json={"is_active": True}, after_json={"is_active": False}),
        AuditLog(entity_type="Service", entity_id=custom.id, action="CUSTOMIZE_COPY",
                 user_id=current_user.id, after_json={"source_service_id": str(source.id), "local": True}),
    ])
    await db.flush()
    return custom


@router.put("/services/{service_id}", response_model=ServiceResponse)
async def update_service(
    service_id: UUID,
    data: ServiceUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    service = await db.get(Service, service_id)
    if not service:
        raise HTTPException(status_code=404, detail="Услуга не найдена")
    updates = data.model_dump(exclude_unset=True)
    updates = {key: value for key, value in updates.items() if getattr(service, key) != value}
    if service.catalog_key and set(updates) - {"is_active"}:
        raise HTTPException(status_code=409, detail="Импортированный тариф неизменяем. Сначала создайте локальную копию для центра.")
    if "diagnosis_codes" in updates:
        await _validate_service_diagnosis_codes(db, updates["diagnosis_codes"] or [])
    before = {key: str(getattr(service, key)) if getattr(service, key) is not None else None for key in updates}
    content_updates = set(updates) - {"is_active"}
    used = content_updates and await db.scalar(
        select(Order.id).where(Order.service_id == service.id).limit(1)
    )
    archived_service_id = service.id
    if used:
        service.is_active = False
        values = {
            key: getattr(service, key)
            for key in (
                "code_gombp", "code_osms", "name_ru", "name_kz", "modality", "body_part",
                "diagnosis_codes", "tariff_gombp", "tariff_osms", "tariff_paid", "duration_min",
                "contrast_agent", "valid_from", "valid_to", "is_active", "tariff_reference", "import_metadata",
            )
        }
        values.update(updates)
        values.update({
            "version": (service.version or 1) + 1,
            "valid_from": date.today(),
            "valid_to": None,
            "catalog_key": None,
            "legacy_service_id": service.legacy_service_id or service.id,
        })
        service = Service(**values)
        db.add(service)
        action = "VERSION_CREATE"
    else:
        for key, value in updates.items():
            setattr(service, key, value)
        action = "UPDATE"
    after = {key: str(getattr(service, key)) if getattr(service, key) is not None else None for key in updates}
    db.add(AuditLog(entity_type="Service", entity_id=service.id, action=action,
                    user_id=current_user.id, before_json=before, after_json=after))
    if used:
        db.add(AuditLog(entity_type="Service", entity_id=archived_service_id,
                        action="VERSION_ARCHIVE", user_id=current_user.id,
                        before_json={"is_active": True}, after_json={"is_active": False}))
    await db.flush()
    await db.refresh(service)
    return service


@router.put("/services/{service_id}/referral-settings", response_model=ServiceResponse)
async def update_service_referral_settings(
    service_id: UUID,
    data: ServiceReferralSettings,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    service = await db.get(Service, service_id)
    if not service:
        raise HTTPException(status_code=404, detail="Услуга не найдена")
    await _validate_service_diagnosis_codes(db, data.diagnosis_codes)
    before = {"body_part": service.body_part, "diagnosis_codes": service.diagnosis_codes}
    service.body_part = data.body_part
    service.diagnosis_codes = data.diagnosis_codes
    db.add(AuditLog(
        entity_type="Service", entity_id=service.id, action="REFERRAL_SETTINGS",
        user_id=current_user.id, before_json=before, after_json=data.model_dump(),
    ))
    await db.flush()
    return service


# === Devices ===
@router.get("/devices", response_model=list[DeviceResponse])
async def list_devices(
    modality: str = Query(None),
    status: str = Query(None),
    include_retired: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    query = select(Device)
    if modality:
        query = query.where(Device.modality_type == modality)
    if status:
        query = query.where(Device.status == status)
    elif not include_retired:
        query = query.where(Device.status != "RETIRED")
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/devices/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Аппарат не найден")
    return device


@router.post("/devices", response_model=DeviceResponse)
async def create_device(
    data: DeviceCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    existing = await db.execute(select(Device).where(Device.ae_title == data.ae_title))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Аппарат с таким AE Title уже существует")

    device = Device(**data.model_dump())
    db.add(device)
    await db.flush()
    await db.refresh(device)
    return device


@router.put("/devices/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: UUID,
    data: DeviceUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Аппарат не найден")

    updates = data.model_dump(exclude_unset=True)
    if "ae_title" in updates:
        duplicate = await db.execute(select(Device.id).where(
            Device.ae_title == updates["ae_title"], Device.id != device.id,
        ))
        if duplicate.scalar_one_or_none():
            raise HTTPException(status_code=409, detail="Аппарат с таким AE Title уже существует")
    before = {field: str(getattr(device, field)) if getattr(device, field) is not None else None for field in updates}
    for field, value in updates.items():
        setattr(device, field, value)

    after = {field: str(getattr(device, field)) if getattr(device, field) is not None else None for field in updates}
    db.add(AuditLog(entity_type="Device", entity_id=device.id, action="UPDATE",
                    user_id=current_user.id, before_json=before, after_json=after))
    await db.flush()
    await db.refresh(device)
    return device


@router.delete("/devices/{device_id}")
async def delete_device(
    device_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Аппарат не найден")

    device.status = "RETIRED"
    await db.flush()
    return {"status": "deleted"}


# === ICD-10 ===
@router.get("/icd10", response_model=list[DiagnosisICDResponse])
async def search_icd10(
    q: str = Query(None, min_length=1),
    chapter: str = Query(None),
    service_id: UUID = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    query = select(DiagnosisICD)
    if service_id:
        service = await db.get(Service, service_id)
        if not service:
            raise HTTPException(status_code=404, detail="Услуга не найдена")
        # Explicit configured codes, not clinical eligibility inferred from names.
        query = query.where(DiagnosisICD.code.in_(service.diagnosis_codes or []))
    if q:
        search_lower = f"%{q.lower()}%"
        query = query.where(
            func.lower(DiagnosisICD.name_ru).like(search_lower) |
            func.lower(DiagnosisICD.code).like(search_lower)
        )
    if chapter:
        query = query.where(DiagnosisICD.chapter == chapter)
    query = query.where(DiagnosisICD.is_leaf == True).order_by(DiagnosisICD.code).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/icd10/{icd_id}", response_model=DiagnosisICDResponse)
async def get_icd10(
    icd_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    result = await db.execute(select(DiagnosisICD).where(DiagnosisICD.id == icd_id))
    icd = result.scalar_one_or_none()
    if not icd:
        raise HTTPException(status_code=404, detail="Диагноз не найден")
    return icd


# === Protocol Templates ===
@router.get("/protocol-templates", response_model=list[ProtocolTemplateResponse])
async def list_templates(
    modality: str = Query(None),
    service_id: UUID = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    query = select(ProtocolTemplate).where(ProtocolTemplate.is_active == True)
    if modality:
        query = query.where(ProtocolTemplate.modality == modality)
    if service_id:
        service = await db.get(Service, service_id)
        compatible_ids = [service_id]
        if service and service.legacy_service_id:
            compatible_ids.append(service.legacy_service_id)
        query = query.where(ProtocolTemplate.service_id.in_(compatible_ids))
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/protocol-templates/{template_id}", response_model=ProtocolTemplateResponse)
async def get_template(
    template_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    result = await db.execute(select(ProtocolTemplate).where(ProtocolTemplate.id == template_id))
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден")
    return template


@router.post("/protocol-templates", response_model=ProtocolTemplateResponse)
async def create_template(
    data: ProtocolTemplateCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    template = ProtocolTemplate(**data.model_dump())
    db.add(template)
    await db.flush()
    await db.refresh(template)
    return template


@router.put("/protocol-templates/{template_id}", response_model=ProtocolTemplateResponse)
async def update_template(
    template_id: UUID,
    data: ProtocolTemplateUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    result = await db.execute(select(ProtocolTemplate).where(ProtocolTemplate.id == template_id))
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(template, field, value)

    await db.flush()
    await db.refresh(template)
    return template


# === Organization ===
@router.get("/organization")
async def get_organization(
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    result = await db.execute(select(Organization).limit(1))
    org = result.scalar_one_or_none()
    if not org:
        return {"name_ru": "", "license_number": "", "address": "", "phone": ""}
    return {
        "id": str(org.id),
        "name_ru": org.name_ru,
        "name_kz": org.name_kz,
        "license_number": org.license_number,
        "address": org.address,
        "phone": org.phone,
    }


@router.put("/organization")
async def update_organization(
    data: OrganizationUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    result = await db.execute(select(Organization).limit(1))
    org = result.scalar_one_or_none()
    if not org:
        org = Organization(**data.model_dump(exclude_unset=True))
        db.add(org)
    else:
        for field, value in data.model_dump(exclude_unset=True).items():
            if hasattr(org, field):
                setattr(org, field, value)
    await db.flush()
    await db.refresh(org)
    return {"status": "updated"}
