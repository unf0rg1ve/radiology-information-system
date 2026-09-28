"""
Archiver service for hot/cold data management.
"""
import json
import hashlib
import logging
import os
import time
from datetime import datetime, timedelta
from uuid import UUID
from typing import Optional

import aiofiles
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.utils import utc_now
from app.models.patient import Patient
from app.models.order import Order, OrderStatus
from app.models.report import Report
from app.models.archive_queue import ArchiveQueue
from app.models.archive_log import ArchiveLog

logger = logging.getLogger(__name__)
settings = get_settings()

ARCHIVE_AFTER_DAYS = int(os.environ.get("ARCHIVE_AFTER_DAYS", "30"))


async def _serialize_patient_data(patient: Patient, db: AsyncSession) -> dict:
    """Serialize patient with all orders and reports."""
    orders_result = await db.execute(
        select(Order).where(Order.patient_id == patient.id)
    )
    orders = orders_result.scalars().all()

    orders_data = []
    reports_data = []
    for order in orders:
        order_dict = {
            "id": str(order.id),
            "accession_number": order.accession_number,
            "modality": order.modality,
            "body_part": order.body_part,
            "priority": order.priority,
            "financing_type": order.financing_type,
            "referring_physician_name": order.referring_physician_name,
            "clinical_notes": order.clinical_notes,
            "contrast_agent": order.contrast_agent,
            "status": order.status.value if hasattr(order.status, 'value') else order.status,
            "cancelled_reason": order.cancelled_reason,
            "arrived_at": order.arrived_at.isoformat() if order.arrived_at else None,
            "issued_at": order.issued_at.isoformat() if order.issued_at else None,
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        orders_data.append(order_dict)

        reports_result = await db.execute(
            select(Report).where(Report.order_id == order.id)
        )
        for r in reports_result.scalars().all():
            reports_data.append({
                "id": str(r.id),
                "order_id": str(r.order_id),
                "radiologist_id": str(r.radiologist_id) if r.radiologist_id else None,
                "description_text": r.description_text,
                "conclusion_text": r.conclusion_text,
                "critical_finding": r.critical_finding,
                "diagnosis_icd_codes": r.diagnosis_icd_codes,
                "status": r.status,
                "version": r.version,
                "signed_at": r.signed_at.isoformat() if r.signed_at else None,
                "issued_at": r.issued_at.isoformat() if r.issued_at else None,
                "content_hash": r.content_hash,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            })

    return {
        "version": "1.0",
        "archived_at": utc_now().isoformat(),
        "patient": {
            "id": str(patient.id),
            "iin": patient.iin,
            "last_name": patient.last_name,
            "first_name": patient.first_name,
            "middle_name": patient.middle_name,
            "birth_date": patient.birth_date.isoformat() if patient.birth_date else None,
            "gender": patient.gender,
            "phone": patient.phone,
            "email": patient.email,
            "benefit_category": patient.benefit_category,
            "notes": patient.notes,
            "created_at": patient.created_at.isoformat() if patient.created_at else None,
        },
        "orders": orders_data,
        "reports": reports_data,
    }


async def run_archive(db: AsyncSession) -> dict:
    """Find archived patients and archive them to file server."""
    cutoff_date = utc_now() - timedelta(days=ARCHIVE_AFTER_DAYS)

    archived_subq = (
        select(Order.patient_id)
        .where(
            and_(
                Order.status == OrderStatus.ISSUED,
                Order.archived == False,
                Order.issued_at <= cutoff_date,
            )
        )
        .distinct()
    )
    archived_patients = await db.execute(archived_subq)
    patient_ids = [row[0] for row in archived_patients.fetchall()]

    if not patient_ids:
        return {"message": "No patients to archive", "archived_count": 0, "total_time_seconds": 0}

    start_time = time.time()
    archived_count = 0
    archive_root = settings.ARCHIVE_PATH

    for patient_id in patient_ids:
        queue_entry = ArchiveQueue(
            patient_id=patient_id,
            status="IN_PROGRESS",
        )
        db.add(queue_entry)
        await db.flush()

        try:
            patient_result = await db.execute(select(Patient).where(Patient.id == patient_id))
            patient = patient_result.scalar_one_or_none()
            if not patient:
                queue_entry.status = "FAILED"
                queue_entry.error_message = "Patient not found"
                continue

            data = await _serialize_patient_data(patient, db)

            now = utc_now()
            archive_dir = os.path.join(archive_root, now.strftime("%Y%m"), str(patient_id))
            os.makedirs(archive_dir, exist_ok=True)

            json_path = os.path.join(archive_dir, "patient.json")
            async with aiofiles.open(json_path, "w", encoding="utf-8") as f:
                await f.write(json.dumps(data, ensure_ascii=False, indent=2))

            sha256 = hashlib.sha256()
            async with aiofiles.open(json_path, "rb") as f:
                content = await f.read()
                sha256.update(content)
            file_hash = sha256.hexdigest()

            async with aiofiles.open(os.path.join(archive_dir, "checksum.sha256"), "w") as f:
                await f.write(f"{file_hash}  patient.json\n")

            file_size = os.path.getsize(json_path)

            patient.archived = True
            patient.archived_at = utc_now()

            orders_result = await db.execute(select(Order).where(Order.patient_id == patient_id))
            for order in orders_result.scalars().all():
                order.archived = True
                order.archived_at = utc_now()

                reports_result = await db.execute(select(Report).where(Report.order_id == order.id))
                for report in reports_result.scalars().all():
                    report.archived = True
                    report.archived_at = utc_now()

            log_entry = ArchiveLog(
                patient_id=patient_id,
                archive_path=json_path,
                archive_hash=file_hash,
                archive_size_bytes=file_size,
                archived_at=utc_now(),
            )
            db.add(log_entry)

            queue_entry.status = "DONE"
            archived_count += 1
            await db.flush()
            logger.info("Archived patient %s -> %s", patient_id, json_path)

        except Exception as e:
            logger.error("Failed to archive patient %s: %s", patient_id, e)
            queue_entry.status = "FAILED"
            queue_entry.error_message = str(e)
            queue_entry.retry_count += 1
            await db.flush()

    total_time = time.time() - start_time
    return {
        "message": f"Archived patients: {archived_count}",
        "archived_count": archived_count,
        "total_time_seconds": round(total_time, 2),
    }


async def get_archived_patient_data(patient_id: UUID) -> Optional[dict]:
    """Read archived patient data from file server."""
    archive_root = settings.ARCHIVE_PATH
    if not os.path.isdir(archive_root):
        return None
    for month_dir in os.listdir(archive_root):
        json_path = os.path.join(archive_root, month_dir, str(patient_id), "patient.json")
        if os.path.exists(json_path):
            async with aiofiles.open(json_path, "r", encoding="utf-8") as f:
                content = await f.read()
            return json.loads(content)
    return None


async def restore_archived_patient(patient_id: UUID, db: AsyncSession) -> bool:
    """Restore archived patient back to active state."""
    patient_result = await db.execute(select(Patient).where(Patient.id == patient_id))
    patient = patient_result.scalar_one_or_none()
    if not patient:
        return False

    patient.archived = False
    patient.archived_at = None

    orders_result = await db.execute(select(Order).where(Order.patient_id == patient_id))
    for order in orders_result.scalars().all():
        order.archived = False
        order.archived_at = None

        reports_result = await db.execute(select(Report).where(Report.order_id == order.id))
        for report in reports_result.scalars().all():
            report.archived = False
            report.archived_at = None

    await db.flush()
    return True
