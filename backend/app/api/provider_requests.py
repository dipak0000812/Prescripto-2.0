import logging
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.requests import CareRequestDetail, serialize_care_request
from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    UserRecordORM,
)
from app.security.auth0 import (
    READ_PROVIDER_REFERRALS,
    RESPOND_TO_PROVIDER_REFERRALS,
    AuthPrincipal,
    require_permission,
)
from app.services.audit import record_audit_event
from app.services.availability import (
    ACCEPTED_BOOKING_STATUSES,
    check_provider_availability,
    notify_next_waitlisted_user,
    provider_booking_lock,
    publish_waitlist_notifications,
)
from app.services.events import event_broker, publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    notify_family_of_provider_response,
    notify_users_with_roles,
)
from app.services.tracking import record_request_event

router = APIRouter(prefix="/provider/requests", tags=["provider requests"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
ProviderReadDep = Annotated[AuthPrincipal, Depends(require_permission(READ_PROVIDER_REFERRALS))]
ProviderRespondDep = Annotated[
    AuthPrincipal,
    Depends(require_permission(RESPOND_TO_PROVIDER_REFERRALS)),
]

logger = logging.getLogger(__name__)

_PROVIDER_INBOX_STATUSES = frozenset(
    {
        "approved_by_admin",
        "sent_to_provider",
        "seen_by_provider",
        "accepted_by_provider",
        "rejected_by_provider",
        "submitted_to_provider",
        "pending_provider_response",
        "provider_accepted",
        "provider_declined",
        "completed",
    }
)
_PROVIDER_ACTIONABLE_STATUSES = frozenset(
    {
        "approved_by_admin",
        "sent_to_provider",
        "seen_by_provider",
        "submitted_to_provider",
        "pending_provider_response",
    }
)


class ProviderRequestRespondPayload(BaseModel):
    decision: Literal["accept", "reject"]
    note: str = Field(default="", max_length=2000)


def _owned_verified_provider_ids(db: Session, provider: AuthPrincipal) -> set[str]:
    apps = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(auth0_subject=provider.subject, status="approved")
        .all()
    )
    app_provider_ids = {row.provider_id for row in apps if row.provider_id}
    direct_rows = (
        db.query(ProviderRecordORM.id)
        .filter(
            ProviderRecordORM.user_id == provider.subject,
            ProviderRecordORM.verification_status == "verified",
            ProviderRecordORM.is_active.is_(True),
        )
        .all()
    )
    candidate_ids = app_provider_ids | {row[0] for row in direct_rows}
    if not candidate_ids:
        raise HTTPException(
            status_code=403,
            detail="An approved provider profile is required",
        )
    verified_rows = (
        db.query(ProviderRecordORM.id)
        .filter(
            ProviderRecordORM.id.in_(candidate_ids),
            ProviderRecordORM.verification_status == "verified",
            ProviderRecordORM.is_active.is_(True),
        )
        .all()
    )
    verified_ids = {row[0] for row in verified_rows}
    if not verified_ids:
        raise HTTPException(
            status_code=403,
            detail="No active, verified provider profile is linked to this account",
        )
    return verified_ids


def _get_owned_approved_request(
    db: Session,
    *,
    request_id: str,
    owned_ids: set[str],
) -> ReferralRecordORM:
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.provider_id not in owned_ids:
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this care request",
        )
    if referral.status not in _PROVIDER_INBOX_STATUSES:
        raise HTTPException(
            status_code=403,
            detail="This care request has not been approved for provider review",
        )
    return referral


@router.get("", response_model=list[CareRequestDetail])
def list_provider_requests(
    db: DbSession,
    settings: SettingsDep,
    provider: ProviderReadDep,
    status: Annotated[str | None, Query()] = None,
) -> list[CareRequestDetail]:
    """List only admin-approved care requests assigned to the authenticated provider."""
    owned_ids = _owned_verified_provider_ids(db, provider)
    clean_status = (status or "").strip()
    if clean_status and clean_status != "all":
        if clean_status not in _PROVIDER_INBOX_STATUSES:
            raise HTTPException(status_code=422, detail="Invalid provider request status filter")
        allowed_statuses = {clean_status}
    else:
        allowed_statuses = _PROVIDER_INBOX_STATUSES

    rows = (
        db.query(ReferralRecordORM)
        .filter(
            ReferralRecordORM.provider_id.in_(owned_ids),
            ReferralRecordORM.status.in_(allowed_statuses),
        )
        .order_by(ReferralRecordORM.created_at.desc())
        .all()
    )
    return [serialize_care_request(db, row, settings=settings) for row in rows]


@router.get("/{request_id}", response_model=CareRequestDetail)
def get_provider_request_detail(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    provider: ProviderReadDep,
) -> CareRequestDetail:
    owned_ids = _owned_verified_provider_ids(db, provider)
    referral = _get_owned_approved_request(db, request_id=request_id, owned_ids=owned_ids)
    return serialize_care_request(db, referral, settings=settings)


@router.post("/{request_id}/seen", response_model=CareRequestDetail)
def mark_provider_request_seen(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    provider: ProviderRespondDep,
) -> CareRequestDetail:
    """Mark an approved request as seen by the assigned provider."""
    owned_ids = _owned_verified_provider_ids(db, provider)
    referral = _get_owned_approved_request(db, request_id=request_id, owned_ids=owned_ids)
    if referral.status == "seen_by_provider":
        return serialize_care_request(db, referral, settings=settings)
    if referral.status not in {"approved_by_admin", "sent_to_provider", "submitted_to_provider"}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot mark request as seen while status is {referral.status}",
        )

    now = datetime.now(UTC)
    prior_status = referral.status
    referral.status = "seen_by_provider"
    referral.seen_by_provider_at = now
    referral.updated_at = now
    record_request_event(
        db,
        referral_id=referral.id,
        event="seen_by_provider",
        from_status=prior_status,
        to_status="seen_by_provider",
        actor_type="provider",
        actor_role="provider",
        actor_id=provider.subject,
        notes="Provider opened the request.",
    )
    if referral.family_auth0_subject:
        req_ref = referral.request_code or referral.tracking_code
        create_in_app_notification(
            db,
            recipient_subject=referral.family_auth0_subject,
            notification_type="request_provider_seen",
            title=f"Provider viewed request {req_ref}",
            body="Your assigned care provider has viewed your request.",
            resource_id=referral.id,
        )

    result = serialize_care_request(db, referral, settings=settings)
    db.commit()
    event_broker.publish_sync(
        event_type="request_provider_seen",
        data={
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "provider_id": referral.provider_id,
            "status": "seen_by_provider",
        },
        roles={"admin", "staff"},
        user_ids={referral.family_auth0_subject} if referral.family_auth0_subject else frozenset(),
    )
    return result


@router.post("/{request_id}/respond", response_model=CareRequestDetail)
def respond_to_provider_request(
    request_id: str,
    payload: ProviderRequestRespondPayload,
    db: DbSession,
    settings: SettingsDep,
    provider: ProviderRespondDep,
) -> CareRequestDetail:
    """Accept or reject an approved care request assigned to the authenticated provider."""
    owned_ids = _owned_verified_provider_ids(db, provider)
    referral = _get_owned_approved_request(db, request_id=request_id, owned_ids=owned_ids)
    if referral.status not in _PROVIDER_ACTIONABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="This care request has already received a response",
        )

    conflict_publish: tuple[str | None, dict] | None = None
    waitlist_events: list[tuple[str, dict]] = []
    target_status = (
        "accepted_by_provider" if payload.decision == "accept" else "rejected_by_provider"
    )
    with provider_booking_lock(db, referral.provider_id) as provider_row:
        referral = _get_owned_approved_request(db, request_id=request_id, owned_ids=owned_ids)
        if referral.status not in _PROVIDER_ACTIONABLE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail="This care request has already received a response",
            )
        if provider_row is None or not provider_row.is_active:
            raise HTTPException(status_code=409, detail="Provider profile is unavailable")

        now = datetime.now(UTC)
        if (
            payload.decision == "accept"
            and settings.enable_availability_checks
            and not settings.public_demo_mode
            and referral.care_start_date is not None
        ):
            snapshot = check_provider_availability(
                db,
                provider=provider_row,
                start_date=referral.care_start_date,
                end_date=referral.care_end_date,
                exclude_referral_id=referral.id,
                statuses=ACCEPTED_BOOKING_STATUSES,
            )
            if not snapshot.is_available:
                prior_status = referral.status
                referral.status = "provider_unavailable"
                referral.updated_at = now
                record_request_event(
                    db,
                    referral_id=referral.id,
                    event="provider_unavailable",
                    from_status=prior_status,
                    to_status="provider_unavailable",
                    actor_type="provider",
                    actor_role="provider",
                    actor_id=provider.subject,
                    notes="Provider capacity reached for the requested dates.",
                )
                record_audit_event(
                    db,
                    actor_id=provider.subject,
                    action="accept_request_conflict",
                    target_type="referral",
                    target_id=referral.id,
                    notes="Provider capacity conflict during acceptance",
                    metadata={"provider_id": referral.provider_id},
                )
                req_ref = referral.request_code or referral.tracking_code
                if referral.family_auth0_subject:
                    create_in_app_notification(
                        db,
                        recipient_subject=referral.family_auth0_subject,
                        recipient_role="patient",
                        notification_type="request_unavailable",
                        title=f"Provider unavailable for {req_ref}",
                        body=(
                            f"{provider_row.name} reached capacity for your requested dates. "
                            "An administrator can help reassign your request."
                        ),
                        resource_id=referral.id,
                    )
                notify_users_with_roles(
                    db,
                    roles={"admin", "staff"},
                    notification_type="request_unavailable",
                    title=f"Provider capacity conflict on {req_ref}",
                    body=f"{provider_row.name} had a booking conflict while accepting {req_ref}.",
                    resource_id=referral.id,
                )
                conflict_publish = (
                    referral.family_auth0_subject,
                    {
                        "referral_id": referral.id,
                        "request_code": referral.request_code,
                        "provider_id": referral.provider_id,
                        "status": "provider_unavailable",
                    },
                )
                db.commit()

        if conflict_publish is None:
            default_note = (
                "Accepted by provider." if payload.decision == "accept" else "Declined by provider."
            )
            note_text = payload.note.strip() or default_note
            prior_status = referral.status
            referral.status = target_status
            referral.responded_at = now
            referral.updated_at = now

            record_request_event(
                db,
                referral_id=referral.id,
                event=target_status,
                from_status=prior_status,
                to_status=target_status,
                actor_type="provider",
                actor_role="provider",
                actor_id=provider.subject,
                notes=note_text,
            )
            record_audit_event(
                db,
                actor_id=provider.subject,
                action="accept_request" if payload.decision == "accept" else "reject_request",
                target_type="referral",
                target_id=referral.id,
                notes=note_text,
                metadata={
                    "provider_id": referral.provider_id,
                    "request_code": referral.request_code,
                },
            )

            verb = "accepted" if payload.decision == "accept" else "declined"
            req_ref = referral.request_code or referral.tracking_code
            if referral.family_auth0_subject:
                create_in_app_notification(
                    db,
                    recipient_subject=referral.family_auth0_subject,
                    recipient_role="patient",
                    notification_type="provider_response",
                    title=f"Request {req_ref} {verb}",
                    body=f"{provider_row.name} {verb} your care request.",
                    resource_id=referral.id,
                )
            notify_users_with_roles(
                db,
                roles={"admin", "staff"},
                notification_type="provider_response",
                title=f"Provider {verb} request {req_ref}",
                body=f"{provider_row.name} {verb} care request {req_ref}.",
                resource_id=referral.id,
            )

            family_email = referral.patient_email
            if not family_email and referral.family_auth0_subject:
                family_user = (
                    db.query(UserRecordORM)
                    .filter_by(auth0_subject=referral.family_auth0_subject)
                    .one_or_none()
                )
                family_email = family_user.email if family_user is not None else None
            if family_email:
                try:
                    notify_family_of_provider_response(
                        db,
                        settings=settings,
                        family_email=family_email,
                        referral_id=referral.id,
                        provider_name=provider_row.name,
                        status=target_status,
                        response=note_text,
                    )
                except NotificationDeliveryError as exc:
                    logger.warning(
                        "Failed to queue patient notification", extra={"error": str(exc)}
                    )

            if payload.decision == "reject":
                waitlist_events = notify_next_waitlisted_user(
                    db,
                    settings=settings,
                    provider_id=referral.provider_id,
                    freed_start_date=referral.care_start_date,
                    freed_end_date=referral.care_end_date,
                )

            result = serialize_care_request(db, referral, settings=settings)
            db.commit()

    if conflict_publish is not None:
        family_subject, conflict_payload = conflict_publish
        event_broker.publish_sync(
            event_type="request_unavailable",
            data=conflict_payload,
            roles={"admin", "staff"},
            user_ids={family_subject} if family_subject else frozenset(),
        )
        raise HTTPException(
            status_code=409,
            detail="Provider has reached capacity for these care dates",
        )

    payload_data = {
        "referral_id": referral.id,
        "request_code": referral.request_code,
        "tracking_code": referral.tracking_code,
        "provider_id": referral.provider_id,
        "status": target_status,
    }
    publish_admin_event("request_provider_responded", payload_data)
    if referral.family_auth0_subject:
        event_broker.publish_sync(
            event_type="request_provider_responded",
            data=payload_data,
            user_ids={referral.family_auth0_subject},
        )
    if waitlist_events:
        publish_waitlist_notifications(waitlist_events)
    return result
