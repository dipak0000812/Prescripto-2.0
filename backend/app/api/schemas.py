from pydantic import BaseModel, Field
from typing import Literal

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


class ReferralStatusUpdateRequest(BaseModel):
    status: Literal[
        "contacted_provider",
        "submitted_to_provider",
        "provider_accepted",
        "provider_declined",
        "completed",
        "cancelled",
    ]
    notes: str = Field(min_length=10, max_length=2000)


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
