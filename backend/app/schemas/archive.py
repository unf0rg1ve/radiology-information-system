from uuid import UUID
from datetime import datetime
from pydantic import BaseModel


class ArchiveQueueResponse(BaseModel):
    id: UUID
    patient_id: UUID
    status: str
    error_message: str | None = None
    retry_count: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ArchiveLogResponse(BaseModel):
    id: UUID
    patient_id: UUID
    archive_path: str
    archive_hash: str
    archive_size_bytes: int
    archived_at: datetime

    class Config:
        from_attributes = True


class ArchiveRunResponse(BaseModel):
    message: str
    archived_count: int
    total_time_seconds: float


class ArchiveRestoreResponse(BaseModel):
    message: str
    patient_id: UUID
