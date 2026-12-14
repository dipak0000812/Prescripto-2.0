from contextlib import suppress
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.tables import (
    ProviderRecordORM,
    ReferralRecordORM,
    RequestComplaintRecordORM,
    UserRecordORM,
)
from app.services.events import publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    enqueue_notification,
    notify_users_with_roles,
)
from app.services.tracking import record_request_event

ACCEPTED_COMPLAINT_EXCLUSIONS = frozenset({"accepted_by_provider", "provider_accepted", "accepted"})
TERMINAL_COMPLAINT_EXCLUSIONS = frozenset(
    {
        "rejected_by_provider",
        "provider_declined",
        "rejected_by_admin",
        "provider_unavailable",
        "withdrawn",
        "cancelled",
        "completed",
        "awaiting_confirmation",
    }
)
NON_OVERDUE_STATUSES = (
    ACCEPTED_COMPLAINT_EXCLUSIONS | TERMINAL_COMPLAINT_EXCLUSIONS | {"complaint_raised"}
)


class ComplaintDetail(BaseModel):
    id: str
    referral_id: str
    request_code: str | None = None
    tracking_code: str | None = None
    provider_id: str
    provider_name: str | None = None
    reassigned_provider_id: str | None = None
    reassigned_provider_name: str | None = None
    user_subject: str
    patient_name: str | None = None
    patient_phone: str | None = None
    patient_email: str | None = None
    reason: str
    status: str
    resolution_note: str | None = None
    resolved_by: str | None = None
    resolved_at: str | None = None
    request_status: str
    request_submitted_at: str
    care_start_date: str | None = None
    care_end_date: str | None = None
    created_at: str
    updated_at: str


def ensure_utc(value: datetime) -> datetime:
    """Attach UTC timezone info when reading naive datetimes (such as SQLite timestamps)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def has_open_complaint(db: Session, referral_id: str) -> bool:
    """Return True if an unresolved complaint currently exists for the referral."""
    return (
        db.query(RequestComplaintRecordORM.id)
        .filter_by(referral_id=referral_id, status="open")
        .first()
        is not None
    )


def is_request_complaint_eligible(
    db: Session,
    referral: ReferralRecordORM,
    *,
    settings: Settings,
    now: datetime | None = None,
) -> bool:
    """Check whether a care request qualifies for raising a patient emergency complaint."""
    if referral.status in NON_OVERDUE_STATUSES:
        return False
    current = now or datetime.now(UTC)
    threshold = timedelta(hours=settings.complaint_after_hours)
    if (current - ensure_utc(referral.created_at)) < threshold:
        return False
    return not has_open_complaint(db, referral.id)


def serialize_complaint(
    db: Session,
    complaint: RequestComplaintRecordORM,
    *,
    referral: ReferralRecordORM | None = None,
) -> ComplaintDetail:
    """Serialize a complaint record enriched with referral and provider context."""
    ref = referral or db.get(ReferralRecordORM, complaint.referral_id)
    provider = db.get(ProviderRecordORM, ref.provider_id) if ref is not None else None
    reassigned_provider = (
        db.get(ProviderRecordORM, complaint.reassigned_provider_id)
        if complaint.reassigned_provider_id
        else None
    )
    user = db.get(UserRecordORM, complaint.user_subject)
    patient_email = (ref.patient_email if ref is not None else None) or (
        user.email if user is not None else None
    )
    patient_name = (ref.patient_name if ref is not None else None) or (
        user.display_name if user is not None else None
    )
    return ComplaintDetail(
        id=complaint.id,
        referral_id=complaint.referral_id,
        request_code=ref.request_code if ref is not None else None,
        tracking_code=ref.tracking_code if ref is not None else None,
        provider_id=ref.provider_id if ref is not None else "",
        provider_name=provider.name if provider is not None else None,
        reassigned_provider_id=complaint.reassigned_provider_id,
        reassigned_provider_name=reassigned_provider.name
        if reassigned_provider is not None
        else None,
        user_subject=complaint.user_subject,
        patient_name=patient_name,
        patient_phone=ref.patient_phone if ref is not None else None,
        patient_email=patient_email,
        reason=complaint.reason,
        status=complaint.status,
        resolution_note=complaint.resolution_note,
        resolved_by=complaint.resolved_by,
        resolved_at=complaint.resolved_at.isoformat() if complaint.resolved_at else None,
        request_status=ref.status if ref is not None else "unknown",
        request_submitted_at=(
            ref.created_at.isoformat() if ref is not None else complaint.created_at.isoformat()
        ),
        care_start_date=(
            ref.care_start_date.isoformat() if ref is not None and ref.care_start_date else None
        ),
        care_end_date=(
            ref.care_end_date.isoformat() if ref is not None and ref.care_end_date else None
        ),
        created_at=complaint.created_at.isoformat(),
        updated_at=complaint.updated_at.isoformat(),
    )


def flag_overdue_requests(
    db: Session,
    *,
    settings: Settings,
    now: datetime | None = None,
) -> int:
    """Flag unresolved requests older than complaint_after_hours and alert administrators."""
    current = now or datetime.now(UTC)
    threshold = timedelta(hours=settings.complaint_after_hours)
    candidates = (
        db.query(ReferralRecordORM)
        .filter(
            ReferralRecordORM.flagged_overdue_at.is_(None),
            ReferralRecordORM.status.notin_(tuple(NON_OVERDUE_STATUSES)),
        )
        .all()
    )
    events_to_publish: list[dict] = []
    for row in candidates:
        if (current - ensure_utc(row.created_at)) < threshold:
            continue
        row.flagged_overdue_at = current
        req_ref = row.request_code or row.tracking_code or row.id
        record_request_event(
            db,
            referral_id=row.id,
            event="flagged_overdue",
            from_status=row.status,
            to_status=row.status,
            actor_type="system",
            actor_role="system",
            actor_id="system:overdue-monitor",
            notes=(
                f"Automatically flagged overdue after {settings.complaint_after_hours}h "
                "without provider acceptance."
            ),
        )
        notify_users_with_roles(
            db,
            roles={"admin", "staff"},
            notification_type="request_overdue",
            title=f"Overdue care request {req_ref}",
            body=(
                f"Request {req_ref} has not been accepted within "
                f"{settings.complaint_after_hours} hours."
            ),
            resource_id=row.id,
        )
        if settings.staff_notification_email:
            with suppress(NotificationDeliveryError):
                enqueue_notification(
                    db,
                    settings=settings,
                    recipient=settings.staff_notification_email,
                    subject=f"Overdue Zenkai care request {req_ref}",
                    text=(
                        f"Care request {req_ref} exceeded the "
                        f"{settings.complaint_after_hours}-hour response window."
                    ),
                )
        events_to_publish.append(
            {
                "referral_id": row.id,
                "request_code": row.request_code,
                "tracking_code": row.tracking_code,
                "provider_id": row.provider_id,
                "status": row.status,
                "flagged_overdue_at": current.isoformat(),
            }
        )

    if not events_to_publish:
        return 0

    db.commit()
    for payload in events_to_publish:
        publish_admin_event("request_overdue", payload)
    return len(events_to_publish)
