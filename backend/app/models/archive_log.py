import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Text, BigInteger
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base
from app.core.utils import utc_now


class ArchiveLog(Base):
    __tablename__ = "archive_log"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    archive_path = Column(Text, nullable=False)
    archive_hash = Column(String(64), nullable=False)
    archive_size_bytes = Column(BigInteger, nullable=False)
    archived_at = Column(DateTime(timezone=True), default=utc_now)
