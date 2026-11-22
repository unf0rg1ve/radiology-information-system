import uuid
from datetime import datetime, date
from sqlalchemy import Column, String, Numeric, Integer, Boolean, Date, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, ARRAY, JSONB
from app.core.database import Base


class Service(Base):
    __tablename__ = "services"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code_gombp = Column(String(20), nullable=False)
    code_osms = Column(String(20))
    name_ru = Column(String(300), nullable=False)
    name_kz = Column(String(300))
    modality = Column(String(10), nullable=False)
    body_part = Column(String(100))
    # None = not configured; [] = explicitly no selectable preliminary diagnoses.
    diagnosis_codes = Column(ARRAY(String(10)), nullable=True)
    tariff_gombp = Column(Numeric(10, 2))
    tariff_osms = Column(Numeric(10, 2))
    tariff_paid = Column(Numeric(10, 2))
    duration_min = Column(Integer, nullable=False, default=20)
    contrast_agent = Column(Boolean, default=False)
    valid_from = Column(Date, nullable=False, default=date(2020, 7, 1))
    valid_to = Column(Date)
    version = Column(Integer, nullable=False, default=1)
    is_active = Column(Boolean, default=True)
    catalog_key = Column(String(100), unique=True, nullable=True)
    legacy_service_id = Column(UUID(as_uuid=True), ForeignKey("services.id"), nullable=True)
    # Immutable import evidence, read with the service; not approved billing amounts.
    tariff_reference = Column(JSONB, nullable=True)
    import_metadata = Column(JSONB, nullable=True)
