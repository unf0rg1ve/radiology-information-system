"""
Ollama client for AI-powered report assistance.
"""
import logging
from typing import Optional
from httpx import AsyncClient, Timeout
from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()
OLLAMA_URL = settings.OLLAMA_URL.rstrip("/")

SYSTEM_PROMPT = (
    "Ты — помощник врача-радиолога по оформлению текста наблюдений, уже введённых врачом. "
    "Не интерпретируй снимки, не ставь диагноз, не формулируй медицинский вывод "
    "и не предлагай коды МКБ-10. Отвечай по-русски и не добавляй факты."
)

DRAFT_PROMPT_TEMPLATE = (
    "Помоги структурировать только текст описания наблюдений врача. "
    "Не пиши заключение, вывод или диагноз.\n"
    "Модальность: {modality}\n"
    "Область исследования: {body_part}\n"
    "Клинические заметки: {clinical_notes}\n\n"
    "Верни только структурированный текст описания наблюдений врача."
)


async def _call_ollama(prompt: str, system: Optional[str] = None, max_tokens: int = 512) -> str:
    payload = {
        "model": "qwen2.5:1.5b",
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.3,
            "max_tokens": max_tokens,
        },
    }
    if system:
        payload["system"] = system

    async with AsyncClient(timeout=Timeout(120.0)) as client:
        try:
            response = await client.post(f"{OLLAMA_URL}/api/generate", json=payload)
            response.raise_for_status()
            data = response.json()
            return data.get("response", "").strip()
        except Exception as e:
            logger.error("Ollama request failed: %s", e)
            return ""


async def generate_draft(
    clinical_notes: str,
    modality: str,
    body_part: str,
) -> str:
    prompt = DRAFT_PROMPT_TEMPLATE.format(
        modality=modality or "не указана",
        body_part=body_part or "не указана",
        clinical_notes=clinical_notes or "не указаны",
    )
    return await _call_ollama(prompt, system=SYSTEM_PROMPT, max_tokens=1024)


async def health_check() -> bool:
    async with AsyncClient(timeout=Timeout(5.0)) as client:
        try:
            response = await client.get(f"{OLLAMA_URL}/api/tags")
            response.raise_for_status()
            data = response.json()
            models = [m["name"] for m in data.get("models", [])]
            return any("qwen2.5" in m for m in models)
        except Exception as e:
            logger.warning("Ollama health check failed: %s", e)
            return False
