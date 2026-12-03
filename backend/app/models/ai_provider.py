import uuid
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base
from app.core.utils import utc_now


class AIProviderConfig(Base):
    __tablename__ = "ai_provider_configs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False)
    provider = Column(String(30), nullable=False)
    model = Column(String(200), nullable=False)
    base_url = Column(String(500))
    encrypted_api_key = Column(Text)
    is_active = Column(Boolean, nullable=False, default=True)
    is_default = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class AIRequestLog(Base):
    __tablename__ = "ai_request_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    provider_config_id = Column(UUID(as_uuid=True), ForeignKey("ai_provider_configs.id", ondelete="SET NULL"), nullable=True)
    module = Column(String(40), nullable=False, index=True)
    input_hash = Column(String(64), nullable=False)
    success = Column(Boolean, nullable=False)
    duration_ms = Column(Integer, nullable=True)
    error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
