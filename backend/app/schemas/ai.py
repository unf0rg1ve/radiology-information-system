from pydantic import BaseModel


class AIDraftRequest(BaseModel):
    clinical_notes: str | None = None
    modality: str | None = None
    body_part: str | None = None


class AIDraftResponse(BaseModel):
    description_text: str = ""


class AIHealthResponse(BaseModel):
    available: bool
    model: str = "qwen2.5:1.5b"
