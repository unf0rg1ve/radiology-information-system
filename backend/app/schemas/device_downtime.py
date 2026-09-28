from datetime import datetime, timezone
from uuid import UUID

from pydantic import BaseModel, model_validator


class DeviceDowntimeCreate(BaseModel):
    starts_at: datetime
    ends_at: datetime
    reason: str | None = None

    @model_validator(mode="after")
    def validate_window(self):
        starts_at = self.starts_at
        ends_at = self.ends_at
        starts_at = starts_at.replace(tzinfo=timezone.utc) if starts_at.tzinfo is None else starts_at.astimezone(timezone.utc)
        ends_at = ends_at.replace(tzinfo=timezone.utc) if ends_at.tzinfo is None else ends_at.astimezone(timezone.utc)
        if ends_at <= starts_at:
            raise ValueError("Время окончания простоя должно быть позже времени начала")
        return self


class DeviceDowntimeResponse(BaseModel):
    id: UUID
    device_id: UUID
    starts_at: datetime
    ends_at: datetime
    reason: str | None = None

    class Config:
        from_attributes = True
