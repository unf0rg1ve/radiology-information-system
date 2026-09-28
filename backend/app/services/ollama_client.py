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
    "Ты — ассистент врача-радиолога. Твоя задача — помочь написать медицинское заключение "
    "по результатам радиологического исследования. Отвечай на русском языке, "
    "используй профессиональную медицинскую терминологию. "
    "Будь краток, точен и структурирован."
)

DRAFT_PROMPT_TEMPLATE = (
    "Напиши заключение радиолога по следующим данным:\n"
    "Модальность: {modality}\n"
    "Область исследования: {body_part}\n"
    "Клинические заметки: {clinical_notes}\n\n"
    "Формат ответа:\n"
    "Описание: [подробное описание]\n"
    "Заключение: [итоговое заключение]"
)

ICD10_PROMPT_TEMPLATE = (
    "На основе следующего заключения радиолога предложи наиболее подходящие "
    "коды МКБ-10 (до 3 вариантов). Ответь в формате: код — описание\n\n"
    "Заключение: {conclusion_text}"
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


async def suggest_icd10(conclusion_text: str) -> list[dict]:
    prompt = ICD10_PROMPT_TEMPLATE.format(conclusion_text=conclusion_text)
    result = await _call_ollama(prompt, system=SYSTEM_PROMPT, max_tokens=512)
    if not result:
        return []
    suggestions = []
    for line in result.split("\n"):
        line = line.strip()
        if " — " in line:
            parts = line.split(" — ", 1)
            suggestions.append({"code": parts[0].strip(), "description": parts[1].strip()})
    return suggestions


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
