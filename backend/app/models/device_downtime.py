import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base
from app.core.utils import utc_now


class DeviceDowntime(Base):
    """A planned or unplanned interval when a device cannot be booked."""

    __tablename__ = "device_downtime"
    __table_args__ = (
        Index("ix_device_downtime_device_window", "device_id", "starts_at", "ends_at"),
        CheckConstraint("ends_at > starts_at", name="ck_device_downtime_positive_window"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    device_id = Column(UUID(as_uuid=True), ForeignKey("devices.id"), nullable=False)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    reason = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
