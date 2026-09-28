from fastapi import APIRouter, HTTPException, Query, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.rbac import any_authenticated
from app.core.database import get_db
from app.schemas.auth import UserMe
from app.adapters.orthanc import orthanc_adapter
from app.models.study import Study
from app.models.order import Order
from app.services.access_control import can_view_order

router = APIRouter(prefix="/dicom", tags=["DICOM"])


@router.get("/viewer-url/{study_instance_uid}")
async def get_viewer_url(
    study_instance_uid: str,
    orthanc_study_id: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    result = await db.execute(
        select(Study).join(Order, Study.order_id == Order.id).where(
            Study.study_instance_uid == study_instance_uid
        )
    )
    study = result.scalar_one_or_none()
    if not study or not study.order or not can_view_order(study.order, current_user):
        raise HTTPException(status_code=404, detail="Снимки не найдены")

    if not await orthanc_adapter.verify_connection():
        raise HTTPException(status_code=503, detail="Orthanc недоступен")

    if not await orthanc_adapter.study_exists(study_instance_uid):
        raise HTTPException(status_code=404, detail="Снимки не найдены в PACS")

    try:
        url = await orthanc_adapter.get_viewer_url(study_instance_uid, orthanc_study_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Снимки не найдены в PACS")

    return {"url": url}
