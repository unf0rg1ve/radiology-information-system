from uuid import UUID
from datetime import datetime, date, time, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy import select, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.core.database import get_db
from app.auth.rbac import registrar_only, any_authenticated, head_only
from app.schemas.auth import UserMe
from app.models.appointment import Appointment
from app.models.device import Device
from app.models.order import Order, OrderStatus
from app.models.service import Service
from app.adapters.orthanc import orthanc_adapter
from app.models.study import Study
from app.services.dicom_uid import generate_study_instance_uid
from app.schemas.schedule import AppointmentCreate, AppointmentUpdate
from app.core.utils import utc_now
from app.models.device_downtime import DeviceDowntime
from app.schemas.device_downtime import DeviceDowntimeCreate, DeviceDowntimeResponse
from app.services.access_control import can_view_order

router = APIRouter(prefix="/schedule", tags=["Schedule"])


def _app_timezone() -> ZoneInfo:
    return ZoneInfo(get_settings().APP_TIMEZONE)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_app_timezone())
    return dt.astimezone(timezone.utc)


def _validate_device_slot(device: Device, slot_start: datetime, slot_end: datetime) -> None:
    """Validate a 30-minute calendar start in the diagnostic center's local time."""
    app_tz = _app_timezone()
    local_start = slot_start.astimezone(app_tz)
    local_end = slot_end.astimezone(app_tz)
    work_start = datetime.combine(local_start.date(), device.schedule_start or time(8, 0), tzinfo=app_tz)
    work_end = datetime.combine(local_start.date(), device.schedule_end or time(18, 0), tzinfo=app_tz)

    if local_start.date() != local_end.date() or local_start < work_start or local_end > work_end:
        raise HTTPException(status_code=422, detail="Выберите время в пределах рабочего графика аппарата")

    offset_seconds = (local_start - work_start).total_seconds()
    if offset_seconds < 0 or offset_seconds % (30 * 60) != 0:
        raise HTTPException(status_code=422, detail="Начало записи должно совпадать со свободным 30-минутным слотом")


async def _check_device_downtime(
    db: AsyncSession,
    device_id: UUID,
    starts_at: datetime,
    ends_at: datetime,
) -> None:
    result = await db.execute(
        select(DeviceDowntime.id).where(
            DeviceDowntime.device_id == device_id,
            DeviceDowntime.starts_at < ends_at,
            DeviceDowntime.ends_at > starts_at,
        ).limit(1)
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Выбранное время попадает в период простоя аппарата")


@router.get("/devices/{device_id}/downtime", response_model=list[DeviceDowntimeResponse])
async def list_device_downtime(
    device_id: UUID,
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    device_result = await db.execute(select(Device.id).where(Device.id == device_id))
    if device_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Аппарат не найден")
    query = select(DeviceDowntime).where(DeviceDowntime.device_id == device_id)
    if date_from:
        query = query.where(DeviceDowntime.ends_at >= datetime.combine(date_from, time.min, tzinfo=_app_timezone()).astimezone(timezone.utc))
    if date_to:
        query = query.where(DeviceDowntime.starts_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=_app_timezone()).astimezone(timezone.utc))
    rows = (await db.execute(query.order_by(DeviceDowntime.starts_at))).scalars().all()
    return rows


@router.post("/devices/{device_id}/downtime", status_code=201, response_model=DeviceDowntimeResponse)
async def create_device_downtime(
    device_id: UUID,
    data: DeviceDowntimeCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(head_only),
):
    device_result = await db.execute(select(Device).where(Device.id == device_id))
    if device_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Аппарат не найден")
    starts_at, ends_at = _as_utc(data.starts_at), _as_utc(data.ends_at)
    if ends_at <= starts_at:
        raise HTTPException(status_code=422, detail="Время окончания простоя должно быть позже времени начала")
    overlapping_appointment = await db.execute(
        select(Appointment.id).where(
            Appointment.device_id == device_id,
            Appointment.slot_start < ends_at,
            Appointment.slot_end > starts_at,
        ).limit(1)
    )
    if overlapping_appointment.scalar_one_or_none():
        raise HTTPException(
            status_code=409,
            detail="В этот период уже есть записи. Перенесите или отмените их перед фиксацией простоя.",
        )
    downtime = DeviceDowntime(
        device_id=device_id,
        starts_at=starts_at,
        ends_at=ends_at,
        reason=data.reason,
        created_by=current_user.id,
    )
    db.add(downtime)
    await db.flush()
    await db.refresh(downtime)
    return downtime


@router.delete("/downtime/{downtime_id}")
async def delete_device_downtime(
    downtime_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(head_only),
):
    result = await db.execute(select(DeviceDowntime).where(DeviceDowntime.id == downtime_id))
    downtime = result.scalar_one_or_none()
    if downtime is None:
        raise HTTPException(status_code=404, detail="Период простоя не найден")
    await db.delete(downtime)
    await db.flush()
    return {"status": "deleted"}


@router.get("/slots")
async def get_slots(
    device_id: UUID,
    date: date = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    # Get device
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Аппарат не найден")
    
    start_dt = datetime.combine(date, time(0, 0), tzinfo=_app_timezone()).astimezone(timezone.utc)
    end_dt = datetime.combine(date + timedelta(days=1), time(0, 0), tzinfo=_app_timezone()).astimezone(timezone.utc)
    
    result = await db.execute(
        select(Appointment).where(
            and_(
                Appointment.device_id == device_id,
                Appointment.slot_start < end_dt,
                Appointment.slot_end > start_dt,
            )
        )
    )
    appointments = result.scalars().all()

    downtime_result = await db.execute(
        select(DeviceDowntime).where(
            DeviceDowntime.device_id == device_id,
            DeviceDowntime.starts_at < end_dt,
            DeviceDowntime.ends_at > start_dt,
        )
    )
    downtime_windows = downtime_result.scalars().all()
    
    # Generate time slots
    slots = []
    current = datetime.combine(date, device.schedule_start or time(8, 0), tzinfo=_app_timezone())
    end = datetime.combine(date, device.schedule_end or time(18, 0), tzinfo=_app_timezone())
    slot_duration = timedelta(minutes=30)  # Default slot duration
    
    while current + slot_duration <= end:
        slot_end = current + slot_duration
        occupied = None
        for appt in appointments:
            if appt.slot_start < slot_end and appt.slot_end > current:
                occupied = appt
                break
        downtime = next(
            (window for window in downtime_windows if window.starts_at < slot_end and window.ends_at > current),
            None,
        )
        
        slots.append({
            "start": current.isoformat(),
            "end": slot_end.isoformat(),
            "occupied": occupied is not None,
            "downtime": {
                "reason": downtime.reason,
                "starts_at": downtime.starts_at.isoformat(),
                "ends_at": downtime.ends_at.isoformat(),
            } if downtime else None,
            "appointment": {
                "is_visible": can_view_order(occupied.order, current_user) if occupied.order else False,
                "id": str(occupied.id) if occupied.order and can_view_order(occupied.order, current_user) else None,
                "order_id": str(occupied.order_id) if occupied.order and can_view_order(occupied.order, current_user) else None,
                "accession_number": occupied.order.accession_number if occupied.order and can_view_order(occupied.order, current_user) else None,
                "order_status": occupied.order.status.value if occupied.order and occupied.order.status and can_view_order(occupied.order, current_user) else None,
                "slot_start": occupied.slot_start.isoformat(),
                "slot_end": occupied.slot_end.isoformat(),
                "patient_name": occupied.order.patient.last_name + " " + occupied.order.patient.first_name if occupied.order and occupied.order.patient and can_view_order(occupied.order, current_user) else None,
            } if occupied else None,
        })
        current = slot_end
    
    return {
        "device_id": str(device_id),
        "device_name": device.name,
        "date": date.isoformat(),
        "slots": slots,
    }


@router.post("/appointments")
async def create_appointment(
    data: AppointmentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(registrar_only),
):
    slot_start = _as_utc(data.slot_start)
    # Determine actual slot duration from order service
    order_result = await db.execute(select(Order).where(Order.id == data.order_id))
    order = order_result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Направление не найдено")
    if not can_view_order(order, current_user):
        raise HTTPException(status_code=404, detail="Направление не найдено")
    if slot_start < utc_now():
        raise HTTPException(status_code=422, detail="Нельзя записать пациента на прошедшее время")

    device_result = await db.execute(select(Device).where(Device.id == data.device_id))
    device = device_result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="Аппарат не найден")
    if device.modality_type.upper() != order.modality.upper():
        raise HTTPException(
            status_code=422,
            detail=(
                f"Несоответствие типа аппарата и модальности исследования. "
                f"Аппарат «{device.name}» — это {device.modality_type}, "
                f"а направление требует {order.modality}. "
                f"Выберите аппарат с модальностью {order.modality}."
            ),
        )
    if device.status != "ACTIVE":
        raise HTTPException(
            status_code=422,
            detail=f"Аппарат «{device.name}» недоступен (статус: {device.status}). Выберите другой аппарат.",
        )

    service_result = await db.execute(select(Service).where(Service.id == order.service_id))
    service = service_result.scalar_one_or_none()
    duration_min = service.duration_min if service and service.duration_min else 30
    actual_slot_end = slot_start + timedelta(minutes=duration_min)
    _validate_device_slot(device, slot_start, actual_slot_end)
    await _check_device_downtime(db, data.device_id, slot_start, actual_slot_end)

    # Check for double booking using actual duration
    result = await db.execute(
        select(Appointment).where(
            and_(
                Appointment.device_id == data.device_id,
                Appointment.slot_start < actual_slot_end,
                Appointment.slot_end > slot_start,
            )
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Слот уже занят")

    appointment = Appointment(
        order_id=data.order_id,
        device_id=data.device_id,
        technologist_id=current_user.id,
        slot_start=slot_start,
        slot_end=actual_slot_end,
    )
    db.add(appointment)
    
    # Update order status
    if order:
        order.status = OrderStatus.SCHEDULED

        # Публикация в DICOM MWL (ТЗ F4.1)
        # Создаём/обновляем Study с валидным DICOM StudyInstanceUID для последующего авто-сопоставления
        study_uid = generate_study_instance_uid()
        study_result = await db.execute(select(Study).where(Study.order_id == data.order_id))
        study = study_result.scalar_one_or_none()
        if study:
            study.study_instance_uid = study_uid
        else:
            study = Study(
                order_id=data.order_id,
                study_instance_uid=study_uid,
            )
            db.add(study)

        try:
            device_result = await db.execute(select(Device).where(Device.id == data.device_id))
            device = device_result.scalar_one_or_none()

            service_result = await db.execute(select(Service).where(Service.id == order.service_id))
            service = service_result.scalar_one_or_none()

            if device and order.patient:
                patient = order.patient
                # Форматы дат по DICOM: YYYYMMDD
                birth_date = patient.birth_date.strftime("%Y%m%d") if patient.birth_date else ""
                scheduled_local = slot_start.astimezone(_app_timezone())
                sched_date = scheduled_local.strftime("%Y%m%d")
                sched_time = scheduled_local.strftime("%H%M%S")

                await orthanc_adapter.publish_mwl(
                    accession_number=order.accession_number,
                    patient_name=f"{patient.last_name}^{patient.first_name}^{patient.middle_name or ''}",
                    patient_id=patient.iin,
                    patient_birth_date=birth_date,
                    patient_sex=patient.gender or "O",
                    study_instance_uid=study_uid,
                    modality=order.modality,
                    ae_title=device.ae_title,
                    scheduled_date=sched_date,
                    scheduled_time=sched_time,
                    procedure_description=service.name_ru if service else order.modality,
                )
        except Exception as e:
            # MWL публикация не критична — логируем ошибку
            import logging
            logging.warning(f"Failed to publish MWL for order {order.id}: {e}")

    await db.flush()
    await db.refresh(appointment)
    return {"id": str(appointment.id), "status": OrderStatus.SCHEDULED.value}


@router.delete("/appointments/{appointment_id}")
async def cancel_appointment(
    appointment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(registrar_only),
):
    result = await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    appointment = result.scalar_one_or_none()
    if not appointment:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    if appointment.order and not can_view_order(appointment.order, current_user):
        raise HTTPException(status_code=404, detail="Запись не найдена")
    
    # Update order status back to NEW
    order_result = await db.execute(select(Order).where(Order.id == appointment.order_id))
    order = order_result.scalar_one_or_none()
    if order:
        order.status = OrderStatus.NEW

    await db.delete(appointment)
    await db.flush()
    return {"status": "cancelled"}


@router.put("/appointments/{appointment_id}")
async def update_appointment(
    appointment_id: UUID,
    data: AppointmentUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(registrar_only),
):
    """Перенос записи на новый слот (ТЗ F3.2)."""
    slot_start = _as_utc(data.slot_start)
    slot_end = _as_utc(data.slot_end)
    result = await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    appointment = result.scalar_one_or_none()
    if not appointment:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    if appointment.order and not can_view_order(appointment.order, current_user):
        raise HTTPException(status_code=404, detail="Запись не найдена")
    if slot_start < utc_now():
        raise HTTPException(status_code=422, detail="Нельзя перенести запись на прошедшее время")
    if slot_end <= slot_start:
        raise HTTPException(status_code=422, detail="Время окончания записи должно быть позже времени начала")
    if slot_end - slot_start != appointment.slot_end - appointment.slot_start:
        raise HTTPException(status_code=422, detail="Длительность исследования нельзя менять при переносе")

    device = await db.get(Device, appointment.device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Аппарат не найден")
    _validate_device_slot(device, slot_start, slot_end)
    await _check_device_downtime(db, appointment.device_id, slot_start, slot_end)

    # Проверяем конфликт с другими записями (исключая текущую)
    conflict_result = await db.execute(
        select(Appointment).where(
            and_(
                Appointment.device_id == appointment.device_id,
                Appointment.id != appointment_id,
                Appointment.slot_start < slot_end,
                Appointment.slot_end > slot_start,
            )
        )
    )
    if conflict_result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Новый слот уже занят")

    appointment.slot_start = slot_start
    appointment.slot_end = slot_end

    await db.flush()
    await db.refresh(appointment)
    return {"id": str(appointment.id), "status": "rescheduled"}
