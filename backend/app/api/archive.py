from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.auth.rbac import admin_only, any_authenticated
from app.schemas.auth import UserMe
from app.schemas.archive import ArchiveRunResponse, ArchiveRestoreResponse
from app.models.patient import Patient
from app.services.archiver import run_archive, get_archived_patient_data, restore_archived_patient

router = APIRouter(prefix="/archive", tags=["Archive"])


@router.post("/run", response_model=ArchiveRunResponse)
async def trigger_archive(
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    """Ручной запуск архивации (Только ADMIN)."""
    result = await run_archive(db)
    await db.commit()
    return result


@router.get("/patients")
async def list_archived_patients(
    page: int = 1,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    """Список архивированных пациентов."""
    query = (
        select(Patient)
        .where(Patient.archived == True)
        .order_by(Patient.archived_at.desc().nullslast())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    result = await db.execute(query)
    patients = result.scalars().all()

    return [
        {
            "patient_id": str(p.id),
            "patient_name": f"{p.last_name} {p.first_name} {p.middle_name or ''}".strip(),
            "iin": p.iin,
            "archived": p.archived,
            "archived_at": p.archived_at.isoformat() if p.archived_at else None,
        }
        for p in patients
    ]


@router.get("/patients/{patient_id}")
async def get_archived_patient(
    patient_id: UUID,
    current_user: UserMe = Depends(any_authenticated),
):
    """Просмотр архивированных данных пациента."""
    data = await get_archived_patient_data(patient_id)
    if not data:
        raise HTTPException(status_code=404, detail="Архивированные данные не найдены")
    return data


@router.post("/patients/{patient_id}/restore", response_model=ArchiveRestoreResponse)
async def restore_patient(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    """Восстановить пациента из архива (Только ADMIN)."""
    success = await restore_archived_patient(patient_id, db)
    if not success:
        raise HTTPException(status_code=404, detail="Пациент не найден")
    await db.commit()
    return {"message": "Пациент восстановлен из архива", "patient_id": patient_id}
