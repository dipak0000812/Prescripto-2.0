from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.schemas import ReferralStatusUpdateRequest
from app.db.database import get_db_session
from app.db.tables import (
    ProviderRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    SessionRecord,
)
from app.models.intake import IntakeRecord
from app.models.provider import ProviderRecord
from app.security.auth0 import require_permission

DbSession = Annotated[Session, Depends(get_db_session)]

router = APIRouter(
    prefix="/admin/referrals",
    tags=["referral administration"],
    dependencies=[Depends(require_permission("manage:referrals"))],
)

ALLOWED_TRANSITIONS = {
    "pending_operator_review": {"contacted_provider", "cancelled"},
    "contacted_provider": {"submitted_to_provider", "cancelled"},
    "submitted_to_provider": {
        "provider_accepted",
        "provider_declined",
        "completed",
        "cancelled",
    },
    "provider_accepted": {"completed", "cancelled"},
    "provider_declined": {"cancelled"},
}


class ReferralQueueItem(BaseModel):
    referral_id: str
    session_id: str
    status: str
    submitted_at: str
    updated_at: str
    contact_verified: bool
    provider: dict
    family: dict
    care_summary: dict


class ReferralEventResponse(BaseModel):
    event: str
    from_status: str | None
    to_status: str
    actor_type: str
    actor_id: str
    notes: str | None
    created_at: str


@router.get("", response_model=list[ReferralQueueItem])
def list_referrals(
    db: DbSession,
    status: str = Query(default="pending_operator_review"),
) -> list[ReferralQueueItem]:
    if status not in {
        "pending_operator_review",
        "contacted_provider",
        "submitted_to_provider",
        "provider_accepted",
        "provider_declined",
        "completed",
        "cancelled",
    }:
        raise HTTPException(status_code=422, detail="Invalid referral status")

    referrals = (
        db.query(ReferralRecordORM)
        .filter_by(status=status)
        .filter(
            ReferralRecordORM.contact_verified_at.is_not(None),
            ReferralRecordORM.share_consent_at.is_not(None),
        )
        .order_by(ReferralRecordORM.created_at.asc())
        .all()
    )
    results: list[ReferralQueueItem] = []
    for referral in referrals:
        session = db.get(SessionRecord, referral.session_id)
        provider_row = db.get(ProviderRecordORM, referral.provider_id)
        if session is None or session.intake is None or provider_row is None:
            continue
        intake = IntakeRecord.model_validate(session.intake.structured_json)
        provider_profile = ProviderRecord.model_validate(provider_row.payload_json)
        provider_contact = provider_row.contact_json or {}
        results.append(
            ReferralQueueItem(
                referral_id=referral.id,
                session_id=session.id,
                status=referral.status,
                submitted_at=referral.created_at.isoformat(),
                updated_at=referral.updated_at.isoformat(),
                contact_verified=referral.contact_verified_at is not None,
                provider={
                    "id": provider_row.id,
                    "name": provider_row.name,
                    "type": provider_row.provider_type,
                    "phone": provider_contact.get("phone"),
                    "email": provider_contact.get("email"),
                    "website": provider_contact.get("website"),
                },
                family={
                    "name": intake.caller.name,
                    "phone": intake.caller.phone,
                    "relationship": intake.caller.relationship_to_care_recipient,
                },
                care_summary={
                    "recipient_age": intake.care_recipient.age,
                    "city": (
                        intake.location_preferences.preferred_city
                        or intake.care_recipient.current_location.city
                    ),
                    "postal_code": intake.preferred_postal_code(),
                    "care_types": intake.care_needs.requested_care_types,
                    "conditions": intake.care_needs.conditions_relevant_to_care,
                    "urgency": intake.timing.urgency,
                    "monthly_budget_max": intake.financial.monthly_budget_max,
                    "languages": intake.preferences.language_preferences,
                    "human_followup_required": intake.safety.human_followup_required,
                },
            )
        )
    return results


@router.post("/{referral_id}/status", response_model=ReferralQueueItem)
def update_referral_status(
    referral_id: str,
    payload: ReferralStatusUpdateRequest,
    db: DbSession,
    staff=Depends(require_permission("manage:referrals")),
) -> ReferralQueueItem:
    referral = db.get(ReferralRecordORM, referral_id)
    if referral is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    if payload.status not in ALLOWED_TRANSITIONS.get(referral.status, set()):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot move referral from {referral.status} to {payload.status}",
        )
    if payload.status == "submitted_to_provider" and (
        referral.contact_verified_at is None or referral.share_consent_at is None
    ):
        raise HTTPException(
            status_code=409,
            detail="Contact verification and provider-sharing consent are required",
        )

    prior_status = referral.status
    referral.status = payload.status
    referral.updated_at = datetime.now(UTC)
    db.add(
        ReferralEventRecordORM(
            referral_id=referral.id,
            event="status_updated",
            from_status=prior_status,
            to_status=payload.status,
            actor_type="staff",
            actor_id=staff.subject,
            notes=payload.notes.strip(),
            metadata_json={},
        )
    )
    db.flush()

    response = list_referrals(db, status=referral.status)
    updated = next((item for item in response if item.referral_id == referral.id), None)
    if updated is None:
        raise HTTPException(status_code=409, detail="Referral details are no longer available")
    return updated


@router.get("/{referral_id}/events", response_model=list[ReferralEventResponse])
def list_referral_events(referral_id: str, db: DbSession) -> list[ReferralEventResponse]:
    referral = db.get(ReferralRecordORM, referral_id)
    if referral is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    events = (
        db.query(ReferralEventRecordORM)
        .filter_by(referral_id=referral_id)
        .order_by(ReferralEventRecordORM.created_at.asc())
        .all()
    )
    return [
        ReferralEventResponse(
            event=event.event,
            from_status=event.from_status,
            to_status=event.to_status,
            actor_type=event.actor_type,
            actor_id=event.actor_id,
            notes=event.notes,
            created_at=event.created_at.isoformat(),
        )
        for event in events
    ]
