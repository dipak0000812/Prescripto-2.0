from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.pagination import paginated_payload
from app.api.schemas import (
    ReferralActionNoteRequest,
    ReferralProviderAssignmentRequest,
    ReferralStatusUpdateRequest,
)
from app.db.database import get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    SessionRecord,
)
from app.models.intake import IntakeRecord
from app.models.provider import ProviderRecord
from app.security.auth0 import AuthPrincipal, require_permission
from app.services.events import event_broker
from app.services.notifications import create_in_app_notification

DbSession = Annotated[Session, Depends(get_db_session)]
StaffDep = Annotated[
    AuthPrincipal,
    Depends(require_permission("manage:referrals")),
]

router = APIRouter(
    prefix="/admin/referrals",
    tags=["referral administration"],
    dependencies=[Depends(require_permission("manage:referrals"))],
)

ALLOWED_TRANSITIONS = {
    "pending_operator_review": {"contacted_provider", "cancelled"},
    "contacted_provider": {"cancelled"},
    "provider_assigned": {"cancelled"},
    "submitted_to_provider": {"cancelled"},
    "provider_accepted": {"completed", "cancelled"},
    "provider_declined": {"cancelled"},
}


class ReferralQueueItem(BaseModel):
    referral_id: str
    tracking_code: str | None = None
    session_id: str
    status: str
    submitted_at: str
    updated_at: str
    responded_at: str | None = None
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


class ReferralProviderOption(BaseModel):
    id: str
    name: str
    provider_type: str
    city: str
    state: str
    postal_code: str
    monthly_min: int
    monthly_max: int
    availability: str
    languages: list[str]


def _approved_provider_rows(db: Session) -> list[ProviderRecordORM]:
    applications = (
        db.query(ProviderApplicationRecordORM)
        .filter(
            ProviderApplicationRecordORM.status == "approved",
            ProviderApplicationRecordORM.provider_id.is_not(None),
        )
        .all()
    )
    approved_ids = {application.provider_id for application in applications}
    if not approved_ids:
        return []
    return (
        db.query(ProviderRecordORM)
        .filter(
            ProviderRecordORM.id.in_(approved_ids),
            ProviderRecordORM.verification_status == "verified",
            ProviderRecordORM.is_active.is_(True),
        )
        .all()
    )


def _queue_item(db: Session, referral: ReferralRecordORM) -> ReferralQueueItem:
    session = db.get(SessionRecord, referral.session_id)
    provider_row = db.get(ProviderRecordORM, referral.provider_id)
    if session is None or session.intake is None or provider_row is None:
        raise HTTPException(status_code=409, detail="Referral details are no longer available")
    intake = IntakeRecord.model_validate(session.intake.structured_json)
    provider_contact = provider_row.contact_json or {}
    return ReferralQueueItem(
        referral_id=referral.id,
        tracking_code=referral.tracking_code,
        session_id=session.id,
        status=referral.status,
        submitted_at=referral.created_at.isoformat(),
        updated_at=referral.updated_at.isoformat(),
        responded_at=referral.responded_at.isoformat() if referral.responded_at else None,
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


@router.get("/providers", response_model=list[ReferralProviderOption])
def list_assignable_providers(db: DbSession) -> list[ReferralProviderOption]:
    options: list[ReferralProviderOption] = []
    for row in _approved_provider_rows(db):
        profile = ProviderRecord.model_validate(row.payload_json)
        if profile.availability.status not in {"accepting_referrals", "limited_capacity"}:
            continue
        options.append(
            ReferralProviderOption(
                id=row.id,
                name=row.name,
                provider_type=row.provider_type,
                city=profile.address.city,
                state=profile.address.state,
                postal_code=profile.address.postal_code,
                monthly_min=profile.pricing.monthly_min,
                monthly_max=profile.pricing.monthly_max,
                availability=profile.availability.status,
                languages=profile.languages,
            )
        )
    return options


@router.get("")
def list_referrals(
    db: DbSession,
    response: Response,
    status: str | None = Query(default=None),
    provider_id: str | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    allowed_statuses = {
        "all",
        "pending_operator_review",
        "contacted_provider",
        "provider_assigned",
        "submitted_to_provider",
        "pending_provider_response",
        "provider_accepted",
        "accepted",
        "provider_declined",
        "rejected",
        "completed",
        "cancelled",
        "withdrawn",
    }
    clean_status = (status or "").strip()
    if clean_status and clean_status not in allowed_statuses:
        raise HTTPException(status_code=422, detail="Invalid referral status")

    query = db.query(ReferralRecordORM).filter(
        ReferralRecordORM.share_consent_at.is_not(None),
        ReferralRecordORM.status != "awaiting_confirmation",
    )
    if clean_status and clean_status != "all":
        query = query.filter_by(status=clean_status)
    clean_provider = (provider_id or "").strip()
    if clean_provider:
        query = query.filter_by(provider_id=clean_provider)

    referrals = query.order_by(ReferralRecordORM.created_at.desc()).all()
    results: list[ReferralQueueItem] = []
    for referral in referrals:
        try:
            results.append(_queue_item(db, referral))
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            continue
    response.headers["X-Total-Count"] = str(len(results))
    if page is not None:
        return paginated_payload(results, page=page, page_size=page_size)
    return results


@router.post("/{referral_id}/assign", response_model=ReferralQueueItem)
def assign_referral_provider(
    referral_id: str,
    payload: ReferralProviderAssignmentRequest,
    db: DbSession,
    staff: StaffDep,
) -> ReferralQueueItem:
    referral = db.get(ReferralRecordORM, referral_id)
    if referral is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    if referral.status not in {"pending_operator_review", "contacted_provider"}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot assign a provider while referral is {referral.status}",
        )
    if referral.contact_verified_at is None or referral.share_consent_at is None:
        raise HTTPException(
            status_code=409,
            detail="Contact verification and provider-sharing consent are required",
        )
    provider_ids = {row.id for row in _approved_provider_rows(db)}
    provider = db.get(ProviderRecordORM, payload.provider_id)
    if provider is None or provider.id not in provider_ids:
        raise HTTPException(
            status_code=422,
            detail="Provider must have an approved application and active verified profile",
        )
    profile = ProviderRecord.model_validate(provider.payload_json)
    if profile.availability.status not in {"accepting_referrals", "limited_capacity"}:
        raise HTTPException(status_code=409, detail="Provider is not accepting referrals")

    prior_status = referral.status
    prior_provider_id = referral.provider_id
    referral.provider_id = provider.id
    referral.status = "provider_assigned"
    referral.updated_at = datetime.now(UTC)
    db.add(
        ReferralEventRecordORM(
            referral_id=referral.id,
            event="provider_assigned",
            from_status=prior_status,
            to_status=referral.status,
            actor_type="staff",
            actor_id=staff.subject,
            notes=payload.notes.strip(),
            metadata_json={
                "previous_provider_id": prior_provider_id,
                "provider_id": provider.id,
            },
        )
    )
    db.flush()
    return _queue_item(db, referral)


@router.post("/{referral_id}/send", response_model=ReferralQueueItem)
def send_referral_to_provider(
    referral_id: str,
    payload: ReferralActionNoteRequest,
    db: DbSession,
    staff: StaffDep,
) -> ReferralQueueItem:
    referral = db.get(ReferralRecordORM, referral_id)
    if referral is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    if referral.status != "provider_assigned":
        raise HTTPException(status_code=409, detail="Assign a provider before sending the referral")
    if referral.contact_verified_at is None or referral.share_consent_at is None:
        raise HTTPException(
            status_code=409,
            detail="Contact verification and provider-sharing consent are required",
        )
    provider_ids = {row.id for row in _approved_provider_rows(db)}
    if referral.provider_id not in provider_ids:
        raise HTTPException(
            status_code=409,
            detail="The assigned provider is no longer approved and active",
        )

    prior_status = referral.status
    referral.status = "submitted_to_provider"
    referral.updated_at = datetime.now(UTC)
    db.add(
        ReferralEventRecordORM(
            referral_id=referral.id,
            event="provider_referral_sent",
            from_status=prior_status,
            to_status=referral.status,
            actor_type="staff",
            actor_id=staff.subject,
            notes=payload.notes.strip(),
            metadata_json={"provider_id": referral.provider_id},
        )
    )
    provider_application = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(provider_id=referral.provider_id, status="approved")
        .first()
    )
    if provider_application is not None:
        create_in_app_notification(
            db,
            recipient_subject=provider_application.auth0_subject,
            notification_type="new_provider_referral",
            title="New patient care request",
            body="Zenkai staff assigned a consented care request to your organization.",
            resource_id=referral.id,
        )
    db.flush()
    item = _queue_item(db, referral)
    db.commit()
    if provider_application is not None:
        event_broker.publish_sync(
            event_type="new_referral",
            data={
                "referral_id": referral.id,
                "tracking_code": referral.tracking_code,
                "provider_id": referral.provider_id,
                "status": referral.status,
            },
            user_ids={provider_application.auth0_subject},
        )
    return item


@router.post("/{referral_id}/status", response_model=ReferralQueueItem)
def update_referral_status(
    referral_id: str,
    payload: ReferralStatusUpdateRequest,
    db: DbSession,
    staff: StaffDep,
) -> ReferralQueueItem:
    referral = db.get(ReferralRecordORM, referral_id)
    if referral is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    if payload.status not in ALLOWED_TRANSITIONS.get(referral.status, set()):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot move referral from {referral.status} to {payload.status}",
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
    return _queue_item(db, referral)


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
