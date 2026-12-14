from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.intake import IntakeRecord


class CreateSessionResponse(BaseModel):
    session_id: str
    state: str
    greeting: str


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1)


class SendMessageResponse(BaseModel):
    content: str
    state: str
    intake: IntakeRecord
    matches: list[dict] | None = None
    care_recommendation: dict | None = None


class SelectProviderRequest(BaseModel):
    provider_id: str


class ContactVerificationCodeRequest(BaseModel):
    code: str = Field(pattern=r"^[0-9]{4,10}$")


class ConfirmReferralRequest(BaseModel):
    share_consent: bool
    send_directly: bool = False


class ReferralStatusUpdateRequest(BaseModel):
    status: Literal[
        "contacted_provider",
        "completed",
        "cancelled",
    ]
    notes: str = Field(min_length=10, max_length=2000)


class ReferralProviderAssignmentRequest(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    notes: str = Field(min_length=10, max_length=2000)


class ReferralActionNoteRequest(BaseModel):
    notes: str = Field(min_length=10, max_length=2000)


class ProviderReferralResponseRequest(BaseModel):
    decision: Literal["accept", "reject"] | None = None
    note: str | None = Field(default=None, max_length=1000)
    status: Literal["provider_accepted", "provider_declined"] | None = None
    response: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_decision_or_status(self) -> "ProviderReferralResponseRequest":
        if self.decision is None and self.status is None:
            raise ValueError("Provide either 'decision' ('accept'|'reject') or 'status'")
        text = (self.note if self.note is not None else self.response or "").strip()
        if len(text) < 1:
            raise ValueError("Provide a response note")
        return self

    def resolved(self) -> tuple[str, str]:
        target_status = (
            "provider_accepted"
            if (self.decision == "accept" or self.status == "provider_accepted")
            else "provider_declined"
        )
        text = (self.note if self.note is not None else self.response or "").strip()
        return target_status, text


class UserProviderRequestRequest(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    share_consent: bool = Field(
        description="Consent to share care summary and contact details with the provider"
    )
    contact_verified: bool = Field(
        description="Phone number has been verified via SMS verification"
    )


class UserProviderRequestResponse(BaseModel):
    reference_id: str
    provider_id: str
    provider_name: str | None
    status: str
    submitted_at: str
    contact_verified: bool


class SessionDetailResponse(BaseModel):
    session_id: str
    state: str
    status: str
    intake: IntakeRecord
    completion_percent: int
    missing_fields: list[str]
    messages: list[dict]
    matches: list[dict]
    care_recommendation: dict | None = None
    referral: dict | None = None
    contact_verified: bool = False
    requires_phone_verification: bool = False


class OperatorSessionResponse(BaseModel):
    session_id: str
    state: str
    status: str
    intake: IntakeRecord
    completion_percent: int
    missing_fields: list[str]
    lead_score: int
    lead_category: str
    lead_breakdown: dict[str, int]
    transcript: list[dict]
    matches: list[dict]
    care_recommendation: dict | None = None
    referral: dict | None = None
