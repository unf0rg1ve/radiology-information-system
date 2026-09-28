# AI Assistant (Ollama CPU) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use inline execution.

**Goal:** Add a local AI assistant that generates draft report descriptions and suggests ICD-10 codes via Ollama running on CPU.

**Architecture:** Ollama runs in a Docker container (CPU-only). Backend makes HTTP POST to Ollama API (`localhost:11434/api/generate`) with clinical context and gets back generated text. Frontend gets an "AI Draft" button in the report editor.

**Tech Stack:** Ollama (Qwen2.5:1.5b), FastAPI, Python httpx, React + Ant Design

---

## Global Constraints

- No GPU required — model runs on CPU only
- All AI calls go through `backend/app/services/ollama_client.py`
- System prompt in Russian for medical radiology context
- Ollama model: `qwen2.5:1.5b` (~1.5GB RAM, runs on CPU)
- Must handle timeout gracefully (models are slow on CPU)
- Follow existing API patterns (Pydantic v2, async httpx)

---

### Task 1: Ollama client service

**Files:**
- Create: `backend/app/services/ollama_client.py`
- Modify: `backend/app/core/config.py` — add `OLLAMA_URL`
- Modify: `backend/requirements.txt` — no changes needed (httpx already exists)

**Interfaces:**
- Consumes: `settings.OLLAMA_URL` from config
- Produces: `generate_draft(clinical_notes, modality, body_part)` → `str`
- Produces: `suggest_icd10(conclusion_text)` → `list[str]`

- [ ] **Step 1: Create ollama_client.py**

```python
"""
Ollama client for AI-powered report assistance.
Communicates with local Ollama server on CPU.
"""
import logging
from typing import Optional
from httpx import AsyncClient, Timeout
from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()
OLLAMA_URL = settings.OLLAMA_URL.rstrip("/")

# System prompt for radiology report generation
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
    """Make a request to Ollama API."""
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
    """Generate a draft report description + conclusion."""
    prompt = DRAFT_PROMPT_TEMPLATE.format(
        modality=modality or "не указана",
        body_part=body_part or "не указана",
        clinical_notes=clinical_notes or "не указаны",
    )
    return await _call_ollama(prompt, system=SYSTEM_PROMPT, max_tokens=1024)


async def suggest_icd10(conclusion_text: str) -> list[dict]:
    """Suggest ICD-10 codes based on conclusion text."""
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
    """Check if Ollama is running and model is loaded."""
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
```

- [ ] **Step 2: Add OLLAMA_URL to config.py**

```python
    OLLAMA_URL: str = os.environ.get("OLLAMA_URL", "http://ollama:11434")
```

- [ ] **Step 3: Commit**

---

### Task 2: AI API router

**Files:**
- Create: `backend/app/api/ai.py`
- Create: `backend/app/schemas/ai.py`
- Modify: `backend/app/api/__init__.py`
- Modify: `backend/app/schemas/__init__.py`
- Modify: `backend/app/main.py`

**Interfaces:**
- Consumes: `ollama_client.generate_draft()`, `ollama_client.suggest_icd10()`, `ollama_client.health_check()`
- Produces: REST endpoints `/api/ai/draft`, `/api/ai/icd10`, `/api/ai/health`

- [ ] **Step 1: Create ai.py schemas**

```python
from pydantic import BaseModel, Field


class AIDraftRequest(BaseModel):
    clinical_notes: str | None = None
    modality: str | None = None
    body_part: str | None = None


class AIDraftResponse(BaseModel):
    description_text: str = ""
    conclusion_text: str = ""


class AIIcd10Suggestion(BaseModel):
    code: str
    description: str


class AIIcd10Request(BaseModel):
    conclusion_text: str = Field(..., min_length=10)


class AIIcd10Response(BaseModel):
    suggestions: list[AIIcd10Suggestion] = []


class AIHealthResponse(BaseModel):
    available: bool
    model: str = "qwen2.5:1.5b"
```

- [ ] **Step 2: Create ai.py API router**

```python
from fastapi import APIRouter, HTTPException, Depends
from app.auth.rbac import radiologist_only
from app.schemas.auth import UserMe
from app.schemas.ai import (
    AIDraftRequest, AIDraftResponse,
    AIIcd10Request, AIIcd10Response,
    AIHealthResponse,
)
from app.services.ollama_client import generate_draft, suggest_icd10, health_check

router = APIRouter(prefix="/ai", tags=["AI"])


@router.post("/draft", response_model=AIDraftResponse)
async def ai_generate_draft(
    data: AIDraftRequest,
    current_user: UserMe = Depends(radiologist_only),
):
    """Сгенерировать черновик заключения с помощью AI."""
    raw = await generate_draft(
        clinical_notes=data.clinical_notes or "",
        modality=data.modality or "",
        body_part=data.body_part or "",
    )
    if not raw:
        raise HTTPException(status_code=503, detail="AI сервис недоступен")

    # Parse: expected format "Описание: ...\nЗаключение: ..."
    description = ""
    conclusion = ""
    in_desc = False
    in_concl = False
    for line in raw.split("\n"):
        line = line.strip()
        if line.lower().startswith("описание"):
            in_desc = True
            in_concl = False
            description += line.split(":", 1)[1].strip() if ":" in line else ""
            continue
        if line.lower().startswith("заключение"):
            in_concl = True
            in_desc = False
            conclusion += line.split(":", 1)[1].strip() if ":" in line else ""
            continue
        if in_desc:
            description += " " + line
        if in_concl:
            conclusion += " " + line

    return AIDraftResponse(
        description_text=description.strip(),
        conclusion_text=conclusion.strip(),
    )


@router.post("/icd10", response_model=AIIcd10Response)
async def ai_suggest_icd10(
    data: AIIcd10Request,
    current_user: UserMe = Depends(radiologist_only),
):
    """Предложить коды МКБ-10 по тексту заключения."""
    suggestions = await suggest_icd10(data.conclusion_text)
    return AIIcd10Response(suggestions=suggestions)


@router.get("/health", response_model=AIHealthResponse)
async def ai_health():
    """Проверить доступность AI сервиса."""
    available = await health_check()
    return AIHealthResponse(available=available)
```

- [ ] **Step 3: Register in api/__init__.py**

```python
from app.api.ai import router as ai_router
```
Add `"ai_router"` to `__all__`.

- [ ] **Step 4: Register in main.py**

```python
from app.api.ai import router as ai_router
app.include_router(ai_router, prefix="/api")
```

- [ ] **Step 5: Update schemas/__init__.py**

Add imports for `AIDraftRequest`, `AIDraftResponse`, `AIIcd10Request`, `AIIcd10Response`, `AIHealthResponse`.

- [ ] **Step 6: Commit**

---

### Task 3: Ollama Docker container

**Files:**
- Modify: `docker-compose.yml`
- Modify: `backend/scripts/seed_refs.py` or create `backend/scripts/pull_ollama_model.py`

- [ ] **Step 1: Add ollama service to docker-compose.yml**

```yaml
  ollama:
    image: ollama/ollama:latest
    container_name: ris-ollama
    restart: unless-stopped
    environment:
      OLLAMA_HOST: 0.0.0.0
    volumes:
      - ollama_data:/root/.ollama
    ports:
      - "11434:11434"
    deploy:
      resources:
        reservations:
          cpus: '2'
          memory: 4G

volumes:
  postgres_data:
  cold_data:
  ollama_data:
```

- [ ] **Step 2: Create backend/scripts/pull_ollama_model.py**

```python
"""Pull Ollama model on startup."""
import asyncio
import httpx
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
OLLAMA_URL = "http://ollama:11434"
MODEL = "qwen2.5:1.5b"


async def pull_model():
    async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
        logger.info("Pulling model %s... (this may take a while)", MODEL)
        response = await client.post(
            f"{OLLAMA_URL}/api/pull",
            json={"name": MODEL},
        )
        response.raise_for_status()
        logger.info("Model %s pulled successfully", MODEL)


if __name__ == "__main__":
    asyncio.run(pull_model())
```

- [ ] **Step 3: Update backend Dockerfile or command to run pull script**

Or add a startup dependency in docker-compose. Simpler: add to backend command:
```
sh -c "alembic upgrade head && python scripts/seed_refs.py && python scripts/pull_ollama_model.py && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
```

- [ ] **Step 4: Commit**

---

### Task 4: Frontend — AI draft button in ReportEditPage

**Files:**
- Modify: `frontend/src/pages/ReportEditPage.tsx`
- Modify: `frontend/src/api/client.ts` — add aiApi
- Modify: `frontend/src/i18n/ru.json` — add AI translations

- [ ] **Step 1: Add aiApi to client.ts**

```typescript
export const aiApi = {
  draft: (data: { clinical_notes?: string; modality?: string; body_part?: string }) =>
    apiClient.post('/ai/draft', data),
  icd10: (data: { conclusion_text: string }) =>
    apiClient.post('/ai/icd10', data),
  health: () => apiClient.get('/ai/health'),
};
```

- [ ] **Step 2: Read ReportEditPage.tsx to understand its structure**

Read file first, then add AI button.

- [ ] **Step 3: Commit**
