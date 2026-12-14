import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.provider import (
    ProviderAddress,
    ProviderAvailability,
    ProviderPricing,
    ProviderSupports,
)

ProviderType = Literal[
    "home_care",
    "assisted_living",
    "memory_care",
    "skilled_nursing",
    "hospice",
    "respite",
]


class ProviderProfileSubmission(BaseModel):
    provider_type: ProviderType
    address: ProviderAddress
    service_area_km: float = Field(default=15.0, gt=0, le=250)
    care_levels: list[str] = Field(default_factory=list, max_length=20)
    supports: ProviderSupports = Field(default_factory=ProviderSupports)
    pricing: ProviderPricing
    payment_options: list[str] = Field(default_factory=list, max_length=20)
    languages: list[str] = Field(min_length=1, max_length=10)
    amenities: list[str] = Field(default_factory=list, max_length=30)
    availability: ProviderAvailability = Field(default_factory=ProviderAvailability)
    notes: str | None = Field(default=None, max_length=2000)


class ProviderApplicationSubmission(BaseModel):
    organization_name: str = Field(min_length=2, max_length=255)
    contact_name: str = Field(min_length=2, max_length=255)
    contact_email: str = Field(min_length=5, max_length=320)
    contact_phone: str = Field(min_length=10, max_length=20)
    website: str | None = Field(default=None, max_length=500)
    license_number: str = Field(min_length=2, max_length=128)
    license_authority: str = Field(min_length=2, max_length=255)
    profile: ProviderProfileSubmission

    @field_validator("contact_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Provide a valid contact email address")
        return normalized

    @field_validator("contact_phone")
    @classmethod
    def validate_indian_phone(cls, value: str) -> str:
        normalized = re.sub(r"[\s().-]", "", value)
        if normalized.startswith("+91"):
            normalized = normalized[3:]
        elif normalized.startswith("91") and len(normalized) == 12:
            normalized = normalized[2:]
        elif normalized.startswith("0") and len(normalized) == 11:
            normalized = normalized[1:]
        if not re.fullmatch(r"[6-9][0-9]{9}", normalized):
            raise ValueError("Provide a valid Indian 10-digit mobile number")
        return f"+91{normalized}"

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("https://", "http://")):
            raise ValueError("Website must start with http:// or https://")
        return value


class ProviderApplicationResponse(BaseModel):
    id: str
    organization_name: str
    contact_name: str
    contact_email: str
    contact_phone: str
    website: str | None
    license_number: str
    license_authority: str
    profile: ProviderProfileSubmission
    status: str
    review_notes: str | None
    rejection_reason: str | None = None
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    provider_id: str | None
    created_at: str
    updated_at: str | None = None


class ProviderApplicationReview(BaseModel):
    verification_notes: str = Field(default="", max_length=2000)


def _strip_required_reason(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) < 3:
        raise ValueError("Reason must be at least 3 characters")
    return cleaned


class ProviderApplicationReject(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return _strip_required_reason(value)


class ProviderDeactivationRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return _strip_required_reason(value)


class ProviderListingResponse(BaseModel):
    id: str
    name: str
    provider_type: str
    city: str
    state: str
    postal_code: str
    contact_phone: str
    contact_email: str
    website: str | None
    verification_status: str
    verified_at: str | None
    is_active: bool
