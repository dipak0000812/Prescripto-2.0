from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, model_validator
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import ProviderRecordORM, ProviderWaitlistRecordORM, ReferralRecordORM
from app.security.auth0 import (
    CREATE_CARE_REQUESTS,
    READ_OWN_CARE_REQUESTS,
    WITHDRAW_OWN_CARE_REQUESTS,
    AuthPrincipal,
    require_permission,
)

router = APIRouter(tags=["waitlists"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


class WaitlistJoinPayload(BaseModel):
    care_start_date: date
    care_end_date: date | None = None
    referral_id: str | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "WaitlistJoinPayload":
        if self.care_end_date is not None and self.care_end_date < self.care_start_date:
            raise ValueError("Care end date cannot be earlier than care start date")
        return self


class WaitlistEntryResponse(BaseModel):
    id: str
    provider_id: str
    provider_name: str | None
    referral_id: str | None
    care_start_date: str | None
    care_end_date: str | None
    status: str
    notified_at: str | None
    created_at: str


def _serialize_waitlist(db: Session, entry: ProviderWaitlistRecordORM) -> WaitlistEntryResponse:
    provider = db.get(ProviderRecordORM, entry.provider_id)
    return WaitlistEntryResponse(
        id=entry.id,
        provider_id=entry.provider_id,
        provider_name=provider.name if provider is not None else None,
        referral_id=entry.referral_id,
        care_start_date=entry.care_start_date.isoformat() if entry.care_start_date else None,
        care_end_date=entry.care_end_date.isoformat() if entry.care_end_date else None,
        status=entry.status,
        notified_at=entry.notified_at.isoformat() if entry.notified_at else None,
        created_at=entry.created_at.isoformat(),
    )


@router.post(
    "/providers/{provider_id}/waitlist",
    response_model=WaitlistEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
def join_provider_waitlist(
    provider_id: str,
    payload: WaitlistJoinPayload,
    db: DbSession,
    settings: SettingsDep,
    patient: Annotated[AuthPrincipal, Depends(require_permission(CREATE_CARE_REQUESTS))],
) -> WaitlistEntryResponse:
    """Join a provider's waitlist for requested dates."""
    allowed_statuses = (
        {"verified", "demo"}
        if (settings.public_demo_mode and not settings.is_real_deployment)
        else {"verified"}
    )
    provider = db.get(ProviderRecordORM, provider_id)
    if (
        provider is None
        or not provider.is_active
        or provider.verification_status not in allowed_statuses
    ):
        raise HTTPException(status_code=404, detail="Verified provider not found")

    if payload.referral_id:
        referral = db.get(ReferralRecordORM, payload.referral_id)
        if referral is None or referral.family_auth0_subject != patient.subject:
            raise HTTPException(status_code=403, detail="Referenced request does not belong to you")

    existing = (
        db.query(ProviderWaitlistRecordORM)
        .filter_by(
            provider_id=provider_id,
            user_subject=patient.subject,
            care_start_date=payload.care_start_date,
            care_end_date=payload.care_end_date,
            status="waiting",
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="You are already on the waitlist for these dates",
        )

    entry = ProviderWaitlistRecordORM(
        provider_id=provider_id,
        user_subject=patient.subject,
        referral_id=payload.referral_id,
        care_start_date=payload.care_start_date,
        care_end_date=payload.care_end_date,
        status="waiting",
    )
    db.add(entry)
    db.flush()
    res = _serialize_waitlist(db, entry)
    db.commit()
    return res


@router.get("/waitlists/mine", response_model=list[WaitlistEntryResponse])
def list_my_waitlists(
    db: DbSession,
    patient: Annotated[AuthPrincipal, Depends(require_permission(READ_OWN_CARE_REQUESTS))],
) -> list[WaitlistEntryResponse]:
    rows = (
        db.query(ProviderWaitlistRecordORM)
        .filter_by(user_subject=patient.subject)
        .order_by(ProviderWaitlistRecordORM.created_at.desc())
        .all()
    )
    return [_serialize_waitlist(db, row) for row in rows]


@router.post("/waitlists/{waitlist_id}/cancel", response_model=WaitlistEntryResponse)
def cancel_waitlist_entry(
    waitlist_id: str,
    db: DbSession,
    patient: Annotated[AuthPrincipal, Depends(require_permission(WITHDRAW_OWN_CARE_REQUESTS))],
) -> WaitlistEntryResponse:
    entry = db.get(ProviderWaitlistRecordORM, waitlist_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Waitlist entry not found")
    if entry.user_subject != patient.subject:
        raise HTTPException(status_code=403, detail="You can only cancel your own waitlist entry")
    if entry.status == "cancelled":
        raise HTTPException(status_code=409, detail="Waitlist entry is already cancelled")
    entry.status = "cancelled"
    entry.updated_at = datetime.now(UTC)
    db.flush()
    res = _serialize_waitlist(db, entry)
    db.commit()
    return res
