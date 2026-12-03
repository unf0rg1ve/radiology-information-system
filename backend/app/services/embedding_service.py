import math
from datetime import datetime, timezone
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.order import Order
from app.models.report import Report
from app.models.report_embedding import ReportEmbedding

settings = get_settings()


def report_text(report: Report, order: Order | None = None) -> str:
    parts = [getattr(order, "modality", "") if order else "", getattr(order, "body_part", "") if order else "",
             report.description_text or "", report.conclusion_text or ""]
    return "\n".join(part.strip() for part in parts if part and part.strip())


async def embed_text(text: str) -> list[float]:
    if not text.strip():
        return []
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(f"{settings.OLLAMA_URL}/api/embed",
                                     json={"model": settings.EMBEDDING_MODEL, "input": text})
        response.raise_for_status()
        payload = response.json()
    embeddings = payload.get("embeddings") or []
    return [float(value) for value in (embeddings[0] if embeddings else [])]


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    return dot / (norm_left * norm_right) if norm_left and norm_right else 0.0


async def rebuild_embeddings(db: AsyncSession, limit: int | None = None) -> int:
    query = select(Report, Order).join(Order, Report.order_id == Order.id).where(Report.status.in_(["SIGNED", "ISSUED"]))
    if limit:
        query = query.limit(limit)
    count = 0
    for report, order in (await db.execute(query)).all():
        vector = await embed_text(report_text(report, order))
        if not vector:
            continue
        existing = (await db.execute(select(ReportEmbedding).where(ReportEmbedding.report_id == report.id))).scalar_one_or_none()
        if existing:
            existing.vector = vector
            existing.model = settings.EMBEDDING_MODEL
            existing.updated_at = datetime.now(timezone.utc)
        else:
            db.add(ReportEmbedding(report_id=report.id, vector=vector, model=settings.EMBEDDING_MODEL))
        count += 1
    await db.commit()
    return count
