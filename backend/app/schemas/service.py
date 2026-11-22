from uuid import UUID
from decimal import Decimal
from datetime import date
from typing import Annotated
from pydantic import BaseModel, Field, field_validator


class ServiceCreate(BaseModel):
    code_gombp: str = Field(min_length=1, max_length=20)
    code_osms: str | None = None
    name_ru: str = Field(min_length=1, max_length=300)
    name_kz: str | None = None
    modality: str = Field(min_length=1, max_length=10)
    body_part: str | None = None
    tariff_gombp: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    tariff_osms: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    tariff_paid: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    diagnosis_codes: list[Annotated[str, Field(pattern=r"^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$", max_length=10)]] | None = None
    duration_min: int = Field(20, gt=0, le=1440)
    contrast_agent: bool = False
    valid_from: date = date(2020, 7, 1)
    valid_to: date | None = None
    version: int = 1
    is_active: bool = True


class ServiceUpdate(BaseModel):
    code_gombp: str | None = Field(None, min_length=1, max_length=20)
    code_osms: str | None = Field(None, max_length=20)
    name_ru: str | None = Field(None, min_length=1, max_length=300)
    name_kz: str | None = Field(None, max_length=300)
    modality: str | None = Field(None, min_length=1, max_length=10)
    body_part: str | None = Field(None, max_length=100)
    diagnosis_codes: list[Annotated[str, Field(pattern=r"^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$", max_length=10)]] | None = None
    tariff_gombp: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    tariff_osms: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    tariff_paid: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2)
    duration_min: int | None = Field(None, gt=0, le=1440)
    contrast_agent: bool | None = None
    is_active: bool | None = None

    @field_validator("code_gombp", "name_ru", "modality")
    @classmethod
    def required_values_not_blank(cls, value: str | None) -> str:
        if value is None or not value.strip():
            raise ValueError("Значение не может быть пустым")
        return value.strip()


class ServiceResponse(BaseModel):
    id: UUID
    code_gombp: str
    code_osms: str | None = None
    name_ru: str
    name_kz: str | None = None
    modality: str
    body_part: str | None = None
    diagnosis_codes: list[str] | None = None
    tariff_gombp: Decimal | None = None
    tariff_osms: Decimal | None = None
    tariff_paid: Decimal | None = None
    duration_min: int
    contrast_agent: bool
    valid_from: date
    valid_to: date | None = None
    version: int | None = None
    is_active: bool
    catalog_key: str | None = None
    legacy_service_id: UUID | None = None
    tariff_reference: dict | None = None
    import_metadata: dict | None = None

    class Config:
        from_attributes = True


class ServiceReferralSettings(BaseModel):
    body_part: str = Field(min_length=1, max_length=100)
    diagnosis_codes: list[Annotated[str, Field(pattern=r"^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$", max_length=10)]] = Field(max_length=1000)

    @field_validator("body_part")
    @classmethod
    def non_blank_body_part(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Укажите область исследования")
        return value.strip()

    @field_validator("diagnosis_codes")
    @classmethod
    def unique_codes(cls, value: list[str]) -> list[str]:
        return sorted(set(value))
