"""Provider-neutral AI boundary. Request bodies are sent to the configured LLM,
but audit records contain only a SHA-256 digest and operational metadata.
"""
import hashlib
import logging
import time
from cryptography.fernet import Fernet, InvalidToken
import httpx
from httpx import AsyncClient, Timeout
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.ai_provider import AIProviderConfig, AIRequestLog

logger = logging.getLogger(__name__)

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "xai": "https://api.x.ai/v1",
    "glm": "https://open.bigmodel.cn/api/paas/v4",
    "kimi": "https://api.moonshot.cn/v1",
}


def _fernet() -> Fernet:
    key = get_settings().AI_ENCRYPTION_KEY
    if not key:
        raise ValueError("AI_ENCRYPTION_KEY is not configured")
    return Fernet(key.encode("ascii"))


def encrypt_api_key(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def _decrypt_api_key(value: str | None) -> str:
    if not value:
        return ""
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Cannot decrypt provider credential; check AI_ENCRYPTION_KEY") from exc


async def provider_summary(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(AIProviderConfig).order_by(AIProviderConfig.created_at))).scalars().all()
    return [{
        "id": str(row.id), "name": row.name, "provider": row.provider,
        "model": row.model, "base_url": row.base_url,
        "is_active": row.is_active, "is_default": row.is_default,
        "has_api_key": bool(row.encrypted_api_key),
    } for row in rows]


async def configure_provider(db: AsyncSession, *, row_id, name: str, provider: str,
                             model: str, base_url: str | None, api_key: str | None,
                             is_active: bool, is_default: bool) -> AIProviderConfig:
    if provider not in {"gemini", "openai", "anthropic", "xai", "glm", "kimi", "ollama"}:
        raise ValueError("Unsupported provider")
    if is_default and not is_active:
        raise ValueError("Default AI provider must be active")
    if provider != "ollama" and api_key and not get_settings().AI_ENCRYPTION_KEY:
        raise ValueError("Set AI_ENCRYPTION_KEY on the server before saving API credentials")
    api_key = api_key.strip() if api_key else None
    row = await db.get(AIProviderConfig, row_id) if row_id else None
    if row_id and not row:
        raise ValueError("Provider configuration not found")
    if not row:
        row = AIProviderConfig(name=name, provider=provider, model=model)
        db.add(row)
    row.name, row.provider, row.model = name, provider, model
    row.base_url = base_url.strip().rstrip("/") if base_url else None
    row.is_active, row.is_default = is_active, is_default
    if api_key:
        row.encrypted_api_key = encrypt_api_key(api_key)
    elif provider == "ollama":
        row.encrypted_api_key = None
    if is_default:
        for other in (await db.execute(select(AIProviderConfig).where(AIProviderConfig.id != row.id))).scalars().all():
            other.is_default = False
    await db.flush()
    return row


async def _active_provider(db: AsyncSession) -> AIProviderConfig:
    row = (await db.execute(select(AIProviderConfig).where(
        AIProviderConfig.is_active.is_(True), AIProviderConfig.is_default.is_(True)
    ))).scalar_one_or_none()
    if not row:
        raise RuntimeError("AI провайдер по умолчанию не настроен")
    if row.provider != "ollama" and not row.encrypted_api_key:
        raise RuntimeError("Добавьте API-ключ для провайдера по умолчанию в настройках ИИ")
    return row


async def _send(provider: AIProviderConfig, prompt: str, system: str, max_tokens: int) -> str:
    key = _decrypt_api_key(provider.encrypted_api_key)
    base = (provider.base_url or DEFAULT_BASE_URLS.get(provider.provider, "")).rstrip("/")
    timeout = Timeout(90.0)
    async with AsyncClient(timeout=timeout) as client:
        if provider.provider == "gemini":
            if not base:
                base = "https://generativelanguage.googleapis.com/v1beta"
            url = f"{base}/models/{provider.model}:generateContent"
            response = await client.post(url, headers={"x-goog-api-key": key}, json={
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens},
            })
            response.raise_for_status()
            return "".join(p.get("text", "") for p in response.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])).strip()
        if provider.provider == "anthropic":
            response = await client.post(f"{base or DEFAULT_BASE_URLS['anthropic']}/v1/messages", headers={
                "x-api-key": key, "anthropic-version": "2023-06-01",
            }, json={"model": provider.model, "max_tokens": max_tokens, "system": system,
                    "messages": [{"role": "user", "content": prompt}]})
            response.raise_for_status()
            return "\n".join(p.get("text", "") for p in response.json().get("content", []) if p.get("type") == "text").strip()
        if provider.provider == "ollama":
            ollama_url = (provider.base_url or get_settings().OLLAMA_URL).rstrip("/")
            response = await client.post(f"{ollama_url}/api/chat", json={
                "model": provider.model, "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "options": {"temperature": 0.2, "num_predict": max_tokens},
            })
            response.raise_for_status()
            return response.json().get("message", {}).get("content", "").strip()
        response = await client.post(f"{base}/chat/completions", headers={
            "Authorization": f"Bearer {key}",
        }, json={"model": provider.model, "temperature": 0.2, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()


async def generate(db: AsyncSession, *, user_id, module: str, prompt: str,
                   input_material: str, system: str = "Ты — помощник врача-рентгенолога. Отвечай на русском языке.",
                   max_tokens: int = 1024) -> str:
    """Call selected model; input_material is hashed but never persisted/logged."""
    config = None
    success = False
    error_code = None
    started = time.perf_counter()
    try:
        config = await _active_provider(db)
        result = await _send(config, prompt, system, max_tokens)
        if not result:
            raise RuntimeError("Модель вернула пустой ответ")
        success = True
        return result
    except Exception as exc:
        error_code = type(exc).__name__[:80]
        raise
    finally:
        # Intentionally exclude patient identifiers, report text, prompts and model output.
        # Only a one-way digest is stored to support operational audit without retaining PHI.
        await log_request(db, user_id=user_id, module=module, input_material=input_material,
                          success=success, provider_config_id=config.id if config else None,
                          duration_ms=round((time.perf_counter() - started) * 1000), error_code=error_code)


async def log_request(db: AsyncSession, *, user_id, module: str, input_material: str,
                      success: bool, provider_config_id=None, duration_ms: int | None = None,
                      error_code: str | None = None) -> None:
    """Persist operational metadata only; never pass prompt/output/PHI here."""
    db.add(AIRequestLog(
        user_id=user_id, provider_config_id=provider_config_id, module=module,
        input_hash=hashlib.sha256(input_material.encode("utf-8")).hexdigest(), success=success,
        duration_ms=duration_ms, error_code=error_code,
    ))
    await db.flush()


async def health(db: AsyncSession) -> tuple[bool, str]:
    try:
        config = await _active_provider(db)
        if config.provider == "ollama":
            base = (config.base_url or get_settings().OLLAMA_URL).rstrip("/")
            async with AsyncClient(timeout=Timeout(5.0)) as client:
                response = await client.get(f"{base}/api/tags")
                response.raise_for_status()
                models = [item.get("name", "") for item in response.json().get("models", [])]
                return any(config.model in item for item in models), config.model
        return bool(_decrypt_api_key(config.encrypted_api_key)), config.model
    except Exception:
        return False, ""


def _connection_error_message(exc: Exception) -> str:
    """Return useful but credential-safe diagnostics for provider connection failures."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return f"Провайдер отклонил API-ключ или доступ (HTTP {status})."
        if status == 404:
            return "Не найдена модель или адрес API (HTTP 404). Проверьте название модели и API URL."
        if status == 429:
            return "Провайдер ограничил запрос: проверьте квоту, лимит запросов или баланс (HTTP 429)."
        if status == 400:
            return "Провайдер отклонил параметры запроса (HTTP 400). Проверьте модель и настройки подключения."
        return f"Провайдер вернул ошибку HTTP {status}."
    if isinstance(exc, httpx.TimeoutException):
        return "Истекло время ожидания ответа провайдера."
    if isinstance(exc, httpx.ConnectError):
        return "Не удалось подключиться к API URL. Проверьте адрес, доступность сервера и сеть."
    if isinstance(exc, ValueError):
        return str(exc)
    return f"Проверка завершилась ошибкой ({type(exc).__name__}). Подробности доступны в журнале сервера."


async def test_provider(db: AsyncSession, *, row_id, user_id) -> tuple[bool, str, str | None]:
    config = await db.get(AIProviderConfig, row_id)
    message = "Проверка соединения. Верни только OK."
    success = False
    error_code = None
    error_message = None
    started = time.perf_counter()
    try:
        if not config:
            error_code = "ProviderNotFound"
            error_message = "Подключение не найдено. Сохраните настройки и повторите проверку."
        elif not config.is_active:
            error_code = "ProviderInactive"
            error_message = "Подключение отключено. Включите его и повторите проверку."
        else:
            answer = await _send(config, message, "Проверка доступности подключения.", 24)
            success = bool(answer)
        if config and config.is_active and not success and not error_message:
            error_code = "EmptyResponse"
            error_message = "Модель ответила пустым сообщением. Проверьте название модели и доступ к ней."
    except Exception as exc:
        error_code = type(exc).__name__[:80]
        error_message = _connection_error_message(exc)
    finally:
        await log_request(db, user_id=user_id, module="connection_test", input_material=message,
                          success=success, provider_config_id=config.id if config else None,
                          duration_ms=round((time.perf_counter() - started) * 1000), error_code=error_code)
    return success, config.model if success and config else "", error_message
