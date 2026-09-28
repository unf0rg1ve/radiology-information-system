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
