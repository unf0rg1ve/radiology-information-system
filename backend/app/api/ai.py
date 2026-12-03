import json
import re
import httpx
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import admin_only, any_authenticated, radiologist_only
from app.core.config import get_settings
from app.core.database import get_db
from app.models.ai_provider import AIProviderConfig
from app.models.order import Order
from app.models.patient import Patient
from app.models.protocol_template import ProtocolTemplate
from app.models.report import Report
from app.models.report_embedding import ReportEmbedding
from app.models.user import User
from app.models.ai_provider import AIRequestLog
from app.schemas.auth import UserMe
from app.services.access_control import apply_order_scope, visible_patient_predicate
from app.services.ai_service import configure_provider, generate, health, log_request, provider_summary, test_provider
from app.services.embedding_service import cosine_similarity, embed_text, rebuild_embeddings, report_text

router = APIRouter(prefix="/ai", tags=["AI"])
SYSTEM = ("Ты — помощник врача-рентгенолога по оформлению и поиску текста. Отвечай по-русски. "
         "Не ставь диагноз, не выбирай и не предлагай коды МКБ-10, не формулируй медицинский вывод. "
         "Не добавляй факты, которых нет во входных данных.")


def _minimize_clinical_text(value: str | None) -> str:
    """Retain clinical wording while removing common direct patient identifiers before LLM transfer."""
    text = value or ""
    text = re.sub(r"(?im)^\s*(?:пациент|фио|иин|телефон|email|e-mail)\s*[:：-].*$", "[идентификатор пациента исключён]", text)
    text = re.sub(r"\b\d{12}\b", "[ИИН исключён]", text)
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[email исключён]", text)
    text = re.sub(r"(?:\+?7|8)[\s().-]*\d{3}[\s().-]*\d{3}[\s().-]*\d{2}[\s().-]*\d{2}", "[телефон исключён]", text)
    return text


def _minimize_values(value):
    if isinstance(value, str):
        return _minimize_clinical_text(value)
    if isinstance(value, dict):
        return {key: _minimize_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_minimize_values(item) for item in value]
    return value


class DraftRequest(BaseModel):
    clinical_notes: str | None = None
    modality: str | None = None
    body_part: str | None = None
    template_id: UUID | None = None


class ReviewRequest(BaseModel):
    description_text: str = ""
    conclusion_text: str = ""
    structured_fields: dict = Field(default_factory=dict)
    template_id: UUID | None = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    patient_id: UUID | None = None
    limit: int = Field(default=10, ge=1, le=30)


class ProviderInput(BaseModel):
    id: UUID | None = None
    name: str = Field(..., min_length=1, max_length=100)
    provider: str
    model: str = Field(..., min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    is_active: bool = True
    is_default: bool = False


async def _template_context(db: AsyncSession, template_id: UUID | None) -> tuple[str, list[dict]]:
    if not template_id:
        return "", []
    template = await db.get(ProtocolTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Шаблон не найден")
    fields = template.fields_schema or []
    hints = "\n".join(f"- {item.get('label_ru', item.get('field_key', 'Раздел'))}: {item.get('default', '')}" for item in fields)
    return f"Шаблон: {template.name_ru}\nПоля:\n{hints}\nОписание-шаблон: {template.description_template or ''}\nЗаключение-шаблон: {template.conclusion_template or ''}", fields


async def _call_or_503(db: AsyncSession, *, current_user: UserMe, module: str, prompt: str,
                       input_material: str, max_tokens: int = 1200) -> str:
    try:
        return await generate(db, user_id=current_user.id, module=module, prompt=prompt,
                              input_material=input_material, system=SYSTEM, max_tokens=max_tokens)
    except Exception as exc:
        # Commit the metadata-only failed attempt before returning an error response.
        await db.commit()
        raise HTTPException(status_code=503, detail="ИИ-сервис недоступен или не настроен") from exc


@router.post("/draft")
async def draft(data: DraftRequest, db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(radiologist_only)):
    template_context, _ = await _template_context(db, data.template_id)
    template_context = _minimize_clinical_text(template_context)
    # Demographics, patient/order identifiers, DICOM tags and contact fields are intentionally excluded.
    minimized_notes = _minimize_clinical_text(data.clinical_notes)
    material = json.dumps({"notes": minimized_notes, "modality": data.modality or "", "body_part": data.body_part or ""}, ensure_ascii=False)
    prompt = ("Подготовь редактируемый текст только для раздела «Описание исследования» на основе "
              "наблюдений, которые ввёл врач. Не интерпретируй снимки, не формулируй медицинский вывод, "
              "диагноз или код МКБ-10. Не подписывай и не сохраняй документ. Если данных недостаточно — "
              f"не додумывай.\n{template_context}\n"
              f"Модальность: {data.modality or 'не указана'}\nОбласть: {data.body_part or 'не указана'}\n"
              f"Наблюдения врача: {minimized_notes or 'не указаны'}\n"
              'Верни только JSON: {"description_text":"..."}')
    raw = await _call_or_503(db, current_user=current_user, module="draft", prompt=prompt, input_material=material)
    try:
        parsed = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
    except (ValueError, json.JSONDecodeError):
        parsed = {"description_text": raw}
    return {"ai_generated": True, "requires_doctor_confirmation": True,
            "description_text": str(parsed.get("description_text", "")),
            "conclusion_text": ""}


@router.post("/review")
async def review(data: ReviewRequest, db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(radiologist_only)):
    template_context, fields = await _template_context(db, data.template_id)
    template_context = _minimize_clinical_text(template_context)
    minimized_fields = _minimize_values(data.structured_fields)
    required = [field for field in fields if field.get("required") or field.get("is_required")]
    missing = [field.get("label_ru", field.get("field_key", "Раздел")) for field in required
               if not minimized_fields.get(field.get("field_key"))]
    if not data.description_text.strip(): missing.append("Описание исследования")
    if not data.conclusion_text.strip(): missing.append("Заключение")
    minimized_description = _minimize_clinical_text(data.description_text)
    minimized_conclusion = _minimize_clinical_text(data.conclusion_text)
    material = json.dumps({"description": minimized_description, "conclusion": minimized_conclusion,
                           "fields": minimized_fields}, ensure_ascii=False, sort_keys=True)
    prompt = ("Проверь заключение перед подписанием. Не исправляй текст и не блокируй подписание; только верни замечания. "
              "Проверь явные противоречия между описанием и выводом, повторы и слишком общие/пустые формулировки. "
              "Верни JSON-массив {section, issue, severity}. Если замечаний нет, верни [].\n"
              f"Шаблон:\n{template_context}\nОписание: {minimized_description}\nВывод: {minimized_conclusion}\n"
              f"Структурированные поля: {json.dumps(minimized_fields, ensure_ascii=False)}")
    raw = await _call_or_503(db, current_user=current_user, module="review", prompt=prompt, input_material=material)
    try:
        parsed = json.loads(raw[raw.index("["):raw.rindex("]") + 1])
        if not isinstance(parsed, list): parsed = []
    except (ValueError, json.JSONDecodeError):
        parsed = [{"section": "Ответ ИИ", "issue": raw[:1000], "severity": "info"}]
    comments = [{"section": "Обязательные поля", "issue": f"Не заполнено: {name}", "severity": "warning"} for name in missing]
    comments.extend(parsed)
    return {"ai_generated": True, "requires_doctor_confirmation": True, "comments": comments}


@router.get("/patients/{patient_id}/summary")
async def patient_summary(patient_id: UUID, db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(any_authenticated)):
    patient_query = select(Patient).where(Patient.id == patient_id)
    if current_user.role == "REFERRER":
        patient_query = patient_query.where(visible_patient_predicate(Patient.id, current_user, Patient.created_by))
    if not (await db.execute(patient_query)).scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Пациент не найден")
    query = select(Report, Order).join(Order, Report.order_id == Order.id).where(Order.patient_id == patient_id).order_by(Report.created_at.desc()).limit(20)
    query = apply_order_scope(query, current_user)
    records = (await db.execute(query)).all()
    # Names, IIN, DOB, contact details, accession numbers, order ids and DICOM metadata are excluded.
    history = [{"date": report.created_at.date().isoformat(), "modality": order.modality,
                "body_part": order.body_part or "", "description": _minimize_clinical_text(report.description_text),
                "conclusion": _minimize_clinical_text(report.conclusion_text)} for report, order in records]
    if not history:
        await log_request(db, user_id=current_user.id, module="patient_summary", input_material=str(patient_id), success=True)
        return {"ai_generated": True, "requires_doctor_confirmation": True, "summary": "Предыдущих заключений нет."}
    material = json.dumps(history, ensure_ascii=False, sort_keys=True)
    prompt = ("Сделай краткую справочную сводку истории: хронология, повторяющиеся находки, динамика. "
              "Не ставь диагноз и явно укажи, если сравнение ограничено.\n"
              f"История: {material}")
    result = await _call_or_503(db, current_user=current_user, module="patient_summary", prompt=prompt, input_material=material)
    return {"ai_generated": True, "requires_doctor_confirmation": True, "summary": result}


@router.post("/search")
async def search(data: SearchRequest, db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(any_authenticated)):
    # Prefer local semantic retrieval. Only clinical text is sent to Ollama; patient identifiers are never included.
    try:
        query_vector = await embed_text(data.query)
        semantic_query = select(ReportEmbedding, Report, Order, Patient).join(Report, ReportEmbedding.report_id == Report.id).join(Order, Report.order_id == Order.id).join(Patient, Order.patient_id == Patient.id)
        if data.patient_id:
            semantic_query = semantic_query.where(Order.patient_id == data.patient_id)
            if current_user.role == "REFERRER" and not (await db.execute(select(Patient).where(Patient.id == data.patient_id, visible_patient_predicate(Patient.id, current_user, Patient.created_by)))).scalar_one_or_none():
                raise HTTPException(status_code=404, detail="Пациент не найден")
        semantic_query = apply_order_scope(semantic_query, current_user)
        candidates = (await db.execute(semantic_query)).all()
        ranked = sorted(((cosine_similarity(query_vector, embedding.vector), report, order, patient) for embedding, report, order, patient in candidates), key=lambda item: item[0], reverse=True)[:data.limit]
        if ranked:
            await log_request(db, user_id=current_user.id, module="search_semantic", input_material=data.query, success=True)
            return {"ai_generated": True, "requires_doctor_confirmation": True, "search_mode": "semantic", "results": [
                {"report_id": str(report.id), "date": report.created_at.date().isoformat(), "patient_name": f"{patient.last_name} {patient.first_name}",
                 "modality": order.modality, "body_part": order.body_part, "conclusion": report.conclusion_text,
                 "similarity": round(score, 4), "matched_terms": []}
                for score, report, order, patient in ranked]}
    except (httpx.HTTPError, ValueError, KeyError):
        pass
    # Local lexical retrieval avoids sending free-text queries or patient identifiers to an external model.
    stopword_roots = ("покаж", "найд", "предыдущ", "исслед", "заключ", "эт", "пациент", "где", "упомин", "орган", "по", "для", "про")
    terms = [word for word in re.findall(r"[\w-]{3,}", data.query.lower())
             if not any(word.startswith(root) for root in stopword_roots)][:8]
    if not terms:
        raise HTTPException(status_code=422, detail="Уточните ключевые слова поиска")
    # Lightweight Russian morphology/clinical synonyms keeps search local (no patient query is sent to an LLM).
    synonyms = {
        "выпот": ["жидкост", "гидроторакс", "плевральн"],
        "плевральный": ["плевральн", "плевра"],
        "плеврального": ["плевральн", "плевра"],
        "грудной": ["грудн", "торакс"],
        "грудная": ["грудн", "торакс"],
        "клетки": ["клетк"],
    }
    term_groups = {}
    for term in terms:
        variants = {term, *synonyms.get(term, [])}
        if len(term) >= 6 and re.search(r"[а-яё]", term):
            variants.add(term[:5])
        term_groups[term] = list(variants)
    query = select(Report, Order, Patient).join(Order, Report.order_id == Order.id).join(Patient, Order.patient_id == Patient.id)
    clauses = [or_(*(or_(Report.description_text.ilike(f"%{variant}%"), Report.conclusion_text.ilike(f"%{variant}%"), Order.body_part.ilike(f"%{variant}%")) for variant in variants)) for variants in term_groups.values()]
    relevance = sum(case((clause, 1), else_=0) for clause in clauses)
    query = query.where(or_(*clauses))
    if data.patient_id:
        query = query.where(Order.patient_id == data.patient_id)
        if current_user.role == "REFERRER" and not (await db.execute(select(Patient).where(Patient.id == data.patient_id, visible_patient_predicate(Patient.id, current_user, Patient.created_by)))).scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Пациент не найден")
    query = apply_order_scope(query, current_user)
    rows = (await db.execute(query.order_by(relevance.desc(), Report.created_at.desc()).limit(data.limit))).all()
    await log_request(db, user_id=current_user.id, module="search", input_material=data.query + str(data.patient_id or ""), success=True)
    return {"ai_generated": True, "requires_doctor_confirmation": True, "search_mode": "lexical_fallback", "results": [
        {"report_id": str(report.id), "date": report.created_at.date().isoformat(), "patient_name": f"{patient.last_name} {patient.first_name}",
         "modality": order.modality, "body_part": order.body_part, "conclusion": report.conclusion_text,
         "matched_terms": [term for term, variants in term_groups.items() if any(variant in f"{report.description_text or ''} {report.conclusion_text or ''} {order.body_part or ''}".lower() for variant in variants)]}
        for report, order, patient in rows]}


@router.post("/embeddings/rebuild")
async def rebuild_report_embeddings(db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(admin_only)):
    try:
        count = await rebuild_embeddings(db)
    except Exception as exc:
        await db.rollback()
        raise HTTPException(status_code=503, detail="Локальная модель embeddinggemma недоступна") from exc
    return {"success": True, "indexed": count, "model": get_settings().EMBEDDING_MODEL}


@router.get("/providers")
async def list_providers(db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(admin_only)):
    return await provider_summary(db)


@router.get("/audit")
async def ai_audit(limit: int = Query(default=100, ge=1, le=500), db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(admin_only)):
    query = (select(AIRequestLog, User, AIProviderConfig)
             .join(User, User.id == AIRequestLog.user_id)
             .outerjoin(AIProviderConfig, AIProviderConfig.id == AIRequestLog.provider_config_id)
             .order_by(AIRequestLog.created_at.desc()).limit(limit))
    rows = (await db.execute(query)).all()
    return [{"id": str(log.id), "user": user.login, "module": log.module, "input_hash": log.input_hash,
             "provider": provider.provider if provider else None, "model": provider.model if provider else None,
             "success": log.success, "duration_ms": log.duration_ms, "error_code": log.error_code,
             "created_at": log.created_at}
            for log, user, provider in rows]


@router.post("/providers")
@router.put("/providers")
async def save_provider(data: ProviderInput, db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(admin_only)):
    try:
        await configure_provider(db, row_id=data.id, name=data.name, provider=data.provider, model=data.model,
                                 base_url=data.base_url, api_key=data.api_key, is_active=data.is_active,
                                 is_default=data.is_default)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await provider_summary(db)


@router.delete("/providers/{provider_id}")
async def delete_provider(provider_id: UUID, db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(admin_only)):
    row = await db.get(AIProviderConfig, provider_id)
    if not row: raise HTTPException(status_code=404, detail="Настройка не найдена")
    await db.delete(row)
    return {"success": True}


@router.post("/providers/{provider_id}/test")
async def test_connection(provider_id: UUID, db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(admin_only)):
    available, model, detail = await test_provider(db, row_id=provider_id, user_id=current_user.id)
    return {"available": available, "model": model, "detail": detail}


@router.get("/health")
async def ai_health(db: AsyncSession = Depends(get_db), current_user: UserMe = Depends(any_authenticated)):
    available, model = await health(db)
    return {"available": available, "model": model}
