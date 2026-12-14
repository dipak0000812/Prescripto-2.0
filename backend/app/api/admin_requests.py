from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.pagination import paginated_payload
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
    VIEW_ADMIN_DASHBOARD,
    AuthPrincipal,
    get_current_principal,
    require_permission,
)
from app.services.audit import record_audit_event
from app.services.availability import (
    ACTIVE_BOOKING_STATUSES,
    check_provider_availability,
    notify_next_waitlisted_user,
    provider_booking_lock,
    publish_waitlist_notifications,
)
from app.services.events import event_broker, publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    enqueue_notification,
    notify_provider_of_new_request,
    notify_users_with_roles,
)
from app.services.tracking import record_request_event

router = APIRouter(prefix="/admin/requests", tags=["admin requests"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
AdminMutatorDep = Annotated[AuthPrincipal, Depends(require_permission("manage:referrals"))]


def _require_admin_reader(
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
) -> AuthPrincipal:
    if principal.permissions.intersection(
        {"manage:referrals", VIEW_ADMIN_DASHBOARD, "read:operator"}
    ) or principal.roles.intersection({"admin", "staff"}):
        return principal
    raise HTTPException(status_code=403, detail="Insufficient permissions")


AdminReaderDep = Annotated[AuthPrincipal, Depends(_require_admin_reader)]

_ALLOWED_STATUS_FILTERS = frozenset(
    {
        "all",
        "submitted",
        "seen_by_admin",
        "approved_by_admin",
        "rejected_by_admin",
        "sent_to_provider",
        "seen_by_provider",
        "accepted_by_provider",
        "rejected_by_provider",
        "provider_unavailable",
        "withdrawn",
        "complaint_raised",
        "pending_operator_review",
        "contacted_provider",
        "provider_assigned",
        "submitted_to_provider",
        "pending_provider_response",
        "provider_accepted",
        "provider_declined",
        "completed",
        "cancelled",
    }
)
_APPROVABLE_STATUSES = frozenset({"submitted", "seen_by_admin", "pending_operator_review"})
_REASSIGNABLE_STATUSES = frozenset(
    {
        "submitted",
        "seen_by_admin",
        "approved_by_admin",
        "sent_to_provider",
        "seen_by_provider",
        "rejected_by_provider",
        "provider_unavailable",
        "complaint_raised",
        "pending_operator_review",
        "contacted_provider",
        "provider_assigned",
        "submitted_to_provider",
        "pending_provider_response",
        "provider_declined",
    }
)


class AdminRequestDecisionPayload(BaseModel):
    note: str = Field(default="", max_length=2000)


class AdminRequestRejectPayload(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Rejection reason must be at least 3 characters")
        return cleaned


class AdminRequestReassignPayload(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=2000)


def _approved_provider_subject(db: Session, provider_id: str) -> str | None:
    app_row = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(provider_id=provider_id, status="approved")
        .order_by(ProviderApplicationRecordORM.created_at.desc())
        .first()
    )
    if app_row is not None:
        return app_row.auth0_subject
    provider = db.get(ProviderRecordORM, provider_id)
    return provider.user_id if provider is not None else None


def _resolve_patient_email(db: Session, referral: ReferralRecordORM) -> str | None:
    if referral.patient_email:
        return referral.patient_email
    if not referral.family_auth0_subject:
        return None
    user = db.get(UserRecordORM, referral.family_auth0_subject)
    return user.email if user is not None else None


def _resolve_provider_email(db: Session, provider: ProviderRecordORM) -> str | None:
    contact = provider.contact_json or {}
    if isinstance(contact.get("email"), str) and contact["email"].strip():
        return str(contact["email"]).strip()
    app_row = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(provider_id=provider.id, status="approved")
        .order_by(ProviderApplicationRecordORM.created_at.desc())
        .first()
    )
    return app_row.contact_email if app_row is not None else None


@router.get("")
def list_admin_requests(
    db: DbSession,
    settings: SettingsDep,
    response: Response,
    _admin: AdminReaderDep,
    status: Annotated[str | None, Query()] = None,
    provider_id: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    overdue: Annotated[bool | None, Query()] = None,
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
    page: Annotated[int | None, Query(ge=1)] = None,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """List and filter all care requests for administrators and staff."""
    clean_status = (status or "").strip()
    if clean_status and clean_status not in _ALLOWED_STATUS_FILTERS:
        raise HTTPException(status_code=422, detail="Invalid request status filter")

    query = db.query(ReferralRecordORM).filter(ReferralRecordORM.status != "awaiting_confirmation")
    if clean_status and clean_status != "all":
        query = query.filter_by(status=clean_status)
    if overdue is True:
        query = query.filter(ReferralRecordORM.flagged_overdue_at.is_not(None))
    elif overdue is False:
        query = query.filter(ReferralRecordORM.flagged_overdue_at.is_(None))
    clean_provider = (provider_id or "").strip()
    if clean_provider:
        query = query.filter_by(provider_id=clean_provider)
    if from_date is not None:
        query = query.filter(
            ReferralRecordORM.created_at
            >= datetime(from_date.year, from_date.month, from_date.day, tzinfo=UTC)
        )
    if to_date is not None:
        query = query.filter(
            ReferralRecordORM.created_at
            <= datetime(to_date.year, to_date.month, to_date.day, 23, 59, 59, tzinfo=UTC)
        )
    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        query = query.filter(
            or_(
                ReferralRecordORM.request_code.ilike(pattern),
                ReferralRecordORM.tracking_code.ilike(pattern),
                ReferralRecordORM.patient_name.ilike(pattern),
                ReferralRecordORM.patient_email.ilike(pattern),
                ReferralRecordORM.care_summary.ilike(pattern),
            )
        )

    rows = query.order_by(ReferralRecordORM.created_at.desc()).all()
    items = [serialize_care_request(db, row, settings=settings) for row in rows]
    response.headers["X-Total-Count"] = str(len(items))
    if page is not None:
        return paginated_payload(items, page=page, page_size=page_size)
    return items


@router.get("/{request_id}", response_model=CareRequestDetail)
def get_admin_request_detail(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    _admin: AdminReaderDep,
) -> CareRequestDetail:
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    return serialize_care_request(db, referral, settings=settings)


@router.post("/{request_id}/seen", response_model=CareRequestDetail)
def mark_request_seen_by_admin(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
) -> CareRequestDetail:
    """Mark a newly submitted request as seen by an administrator."""
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.status == "seen_by_admin":
        return serialize_care_request(db, referral, settings=settings)
    if referral.status not in {"submitted", "pending_operator_review"}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot mark request as seen while status is {referral.status}",
        )

    now = datetime.now(UTC)
    prior_status = referral.status
    referral.status = "seen_by_admin"
    referral.seen_by_admin_at = now
    referral.updated_at = now
    record_request_event(
        db,
        referral_id=referral.id,
        event="seen_by_admin",
        from_status=prior_status,
        to_status="seen_by_admin",
        actor_type="admin",
        actor_role="admin",
        actor_id=admin.subject,
        notes="Request opened by administrator.",
    )
    record_audit_event(
        db,
        actor_id=admin.subject,
        action="mark_request_seen",
        target_type="referral",
        target_id=referral.id,
    )
    if referral.family_auth0_subject:
        create_in_app_notification(
            db,
            recipient_subject=referral.family_auth0_subject,
            notification_type="request_admin_seen",
            title=f"Request {referral.request_code or referral.tracking_code} under review",
            body="An administrator is reviewing your care request.",
            resource_id=referral.id,
        )
    result = serialize_care_request(db, referral, settings=settings)
    db.commit()
    event_broker.publish_sync(
        event_type="request_admin_seen",
        data={
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "status": "seen_by_admin",
        },
        roles={"admin", "staff"},
        user_ids={referral.family_auth0_subject} if referral.family_auth0_subject else frozenset(),
    )
    return result


@router.post("/{request_id}/approve", response_model=CareRequestDetail)
def approve_admin_request(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
    payload: AdminRequestDecisionPayload | None = None,
) -> CareRequestDetail:
    """Approve a care request and forward it to the selected provider's inbox."""
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.status not in _APPROVABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Request cannot be approved while status is {referral.status}",
        )

    allowed_statuses = (
        {"verified", "demo"}
        if (settings.public_demo_mode and not settings.is_real_deployment)
        else {"verified"}
    )
    with provider_booking_lock(db, referral.provider_id) as provider:
        referral = db.get(ReferralRecordORM, request_id)
        if referral is None or referral.status == "awaiting_confirmation":
            raise HTTPException(status_code=404, detail="Care request not found")
        if referral.status not in _APPROVABLE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"Request cannot be approved while status is {referral.status}",
            )
        if (
            provider is None
            or not provider.is_active
            or provider.verification_status not in allowed_statuses
        ):
            raise HTTPException(
                status_code=422,
                detail="Selected provider is not active and verified",
            )

        now = datetime.now(UTC)
        if (
            settings.enable_availability_checks
            and not settings.public_demo_mode
            and referral.care_start_date is not None
        ):
            snapshot = check_provider_availability(
                db,
                provider=provider,
                start_date=referral.care_start_date,
                end_date=referral.care_end_date,
                exclude_referral_id=referral.id,
            )
            if not snapshot.is_available:
                prior_status = referral.status
                referral.status = "provider_unavailable"
                referral.admin_decided_at = now
                referral.admin_decision_reason = "Provider capacity reached for requested dates."
                referral.updated_at = now
                record_request_event(
                    db,
                    referral_id=referral.id,
                    event="provider_unavailable",
                    from_status=prior_status,
                    to_status="provider_unavailable",
                    actor_type="admin",
                    actor_role="admin",
                    actor_id=admin.subject,
                    notes="Selected provider is booked for the requested care dates.",
                )
                record_audit_event(
                    db,
                    actor_id=admin.subject,
                    action="approve_request_conflict",
                    target_type="referral",
                    target_id=referral.id,
                    notes="Provider capacity conflict during approval",
                    metadata={"provider_id": provider.id},
                )
                req_ref = referral.request_code or referral.tracking_code
                if referral.family_auth0_subject:
                    create_in_app_notification(
                        db,
                        recipient_subject=referral.family_auth0_subject,
                        notification_type="request_unavailable",
                        title=f"Provider unavailable for {req_ref}",
                        body=(
                            f"{provider.name} is fully booked for your requested dates. "
                            "An administrator can reassign your request."
                        ),
                        resource_id=referral.id,
                    )
                notify_users_with_roles(
                    db,
                    roles={"admin", "staff"},
                    notification_type="request_unavailable",
                    title=f"Provider unavailable on {req_ref}",
                    body=(
                        f"{provider.name} is already booked for request {req_ref}. "
                        "Reassignment is needed."
                    ),
                    resource_id=referral.id,
                )
                db.commit()
                event_broker.publish_sync(
                    event_type="request_unavailable",
                    data={
                        "referral_id": referral.id,
                        "request_code": referral.request_code,
                        "provider_id": provider.id,
                        "status": "provider_unavailable",
                    },
                    roles={"admin", "staff"},
                    user_ids=(
                        {referral.family_auth0_subject}
                        if referral.family_auth0_subject
                        else frozenset()
                    ),
                )
                raise HTTPException(
                    status_code=409,
                    detail="Provider is unavailable for these care dates",
                )

        note_text = (payload.note.strip() if payload else "") or "Approved by administrator."
        prior_status = referral.status
        referral.admin_decided_at = now
        referral.admin_decision_reason = note_text
        referral.updated_at = now
        record_request_event(
            db,
            referral_id=referral.id,
            event="approved_by_admin",
            from_status=prior_status,
            to_status="approved_by_admin",
            actor_type="admin",
            actor_role="admin",
            actor_id=admin.subject,
            notes=note_text,
        )

        referral.status = "sent_to_provider"
        record_request_event(
            db,
            referral_id=referral.id,
            event="sent_to_provider",
            from_status="approved_by_admin",
            to_status="sent_to_provider",
            actor_type="system",
            actor_role="admin",
            actor_id=admin.subject,
            notes=f"Sent to {provider.name}.",
        )
        record_audit_event(
            db,
            actor_id=admin.subject,
            action="approve_request",
            target_type="referral",
            target_id=referral.id,
            notes=note_text,
            metadata={"provider_id": provider.id},
        )

        req_ref = referral.request_code or referral.tracking_code or referral.id
        if referral.family_auth0_subject:
            create_in_app_notification(
                db,
                recipient_subject=referral.family_auth0_subject,
                recipient_role="patient",
                notification_type="request_admin_approved",
                title=f"Request {req_ref} approved",
                body=f"Your request was approved and sent to {provider.name}.",
                resource_id=referral.id,
            )
        provider_subject = _approved_provider_subject(db, provider.id)
        if provider_subject:
            create_in_app_notification(
                db,
                recipient_subject=provider_subject,
                recipient_role="provider",
                notification_type="new_provider_referral",
                title=f"New care request {req_ref}",
                body="An administrator approved a care request for your organization.",
                resource_id=referral.id,
            )
        patient_email = _resolve_patient_email(db, referral)
        if patient_email:
            with suppress(NotificationDeliveryError):
                enqueue_notification(
                    db,
                    settings=settings,
                    recipient=patient_email,
                    subject=f"Care request {req_ref} sent to {provider.name}",
                    text=(
                        f"Your care request {req_ref} was verified by an administrator and sent to "
                        f"{provider.name}."
                    ),
                )
        provider_email = _resolve_provider_email(db, provider)
        if provider_email:
            with suppress(NotificationDeliveryError):
                notify_provider_of_new_request(
                    db,
                    settings=settings,
                    provider_email=provider_email,
                    provider_name=provider.name,
                    referral_id=req_ref,
                    family_name=referral.patient_name,
                    care_summary=referral.care_summary or "Approved family care request.",
                )

        result = serialize_care_request(db, referral, settings=settings)
        db.commit()

    publish_admin_event(
        "request_admin_decided",
        {
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "provider_id": provider.id,
            "status": "sent_to_provider",
        },
    )
    if referral.family_auth0_subject:
        event_broker.publish_sync(
            event_type="request_admin_decided",
            data={
                "referral_id": referral.id,
                "request_code": referral.request_code,
                "provider_id": provider.id,
                "status": "sent_to_provider",
            },
            user_ids={referral.family_auth0_subject},
        )
    if provider_subject:
        event_payload = {
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "tracking_code": referral.tracking_code,
            "provider_id": provider.id,
            "status": "sent_to_provider",
        }
        event_broker.publish_sync(
            event_type="request_admin_decided",
            data=event_payload,
            user_ids={provider_subject},
        )
        event_broker.publish_sync(
            event_type="new_referral",
            data=event_payload,
            user_ids={provider_subject},
        )
    return result


@router.post("/{request_id}/reject", response_model=CareRequestDetail)
def reject_admin_request(
    request_id: str,
    payload: AdminRequestRejectPayload,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
) -> CareRequestDetail:
    """Reject a care request in the admin review queue with a required reason."""
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.status not in _APPROVABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Request cannot be rejected while status is {referral.status}",
        )

    now = datetime.now(UTC)
    prior_status = referral.status
    referral.status = "rejected_by_admin"
    referral.admin_decided_at = now
    referral.admin_decision_reason = payload.reason
    referral.responded_at = now
    referral.updated_at = now
    record_request_event(
        db,
        referral_id=referral.id,
        event="rejected_by_admin",
        from_status=prior_status,
        to_status="rejected_by_admin",
        actor_type="admin",
        actor_role="admin",
        actor_id=admin.subject,
        notes=payload.reason,
    )
    record_audit_event(
        db,
        actor_id=admin.subject,
        action="reject_request",
        target_type="referral",
        target_id=referral.id,
        notes=payload.reason,
    )
    req_ref = referral.request_code or referral.tracking_code or referral.id
    if referral.family_auth0_subject:
        create_in_app_notification(
            db,
            recipient_subject=referral.family_auth0_subject,
            recipient_role="patient",
            notification_type="request_admin_rejected",
            title=f"Request {req_ref} declined",
            body=f"Administrator note: {payload.reason}",
            resource_id=referral.id,
        )
    patient_email = _resolve_patient_email(db, referral)
    if patient_email:
        with suppress(NotificationDeliveryError):
            enqueue_notification(
                db,
                settings=settings,
                recipient=patient_email,
                subject=f"Care request {req_ref} could not be forwarded",
                text=f"Your care request {req_ref} was declined during review: {payload.reason}",
            )

    result = serialize_care_request(db, referral, settings=settings)
    db.commit()
    event_broker.publish_sync(
        event_type="request_admin_decided",
        data={
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "status": "rejected_by_admin",
            "reason": payload.reason,
        },
        roles={"admin", "staff"},
        user_ids={referral.family_auth0_subject} if referral.family_auth0_subject else frozenset(),
    )
    return result


def perform_admin_reassignment(
    db: Session,
    *,
    request_id: str,
    target_provider_id: str,
    note: str,
    admin_subject: str,
    settings: Settings,
    after_update: Callable[[ReferralRecordORM, ProviderRecordORM, datetime], None] | None = None,
) -> CareRequestDetail:
    """Reassign a request to another active verified provider inside a locked transaction."""
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.status not in _REASSIGNABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot reassign request while status is {referral.status}",
        )

    allowed_statuses = (
        {"verified", "demo"}
        if (settings.public_demo_mode and not settings.is_real_deployment)
        else {"verified"}
    )
    waitlist_events: list[tuple[str, dict]] = []
    with provider_booking_lock(db, target_provider_id) as new_provider:
        referral = db.get(ReferralRecordORM, request_id)
        if referral is None or referral.status == "awaiting_confirmation":
            raise HTTPException(status_code=404, detail="Care request not found")
        if referral.status not in _REASSIGNABLE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot reassign request while status is {referral.status}",
            )
        if (
            new_provider is None
            or not new_provider.is_active
            or new_provider.verification_status not in allowed_statuses
        ):
            raise HTTPException(
                status_code=422,
                detail="Target provider must be active and verified",
            )

        if (
            settings.enable_availability_checks
            and not settings.public_demo_mode
            and referral.care_start_date is not None
        ):
            snapshot = check_provider_availability(
                db,
                provider=new_provider,
                start_date=referral.care_start_date,
                end_date=referral.care_end_date,
                exclude_referral_id=referral.id,
            )
            if not snapshot.is_available:
                raise HTTPException(
                    status_code=409,
                    detail="Target provider is unavailable for the requested dates",
                )

        now = datetime.now(UTC)
        prior_status = referral.status
        prior_provider_id = referral.provider_id
        note_text = note.strip() or f"Reassigned to {new_provider.name}."
        referral.provider_id = new_provider.id
        referral.status = "sent_to_provider"
        referral.seen_by_provider_at = None
        referral.admin_decided_at = now
        referral.admin_decision_reason = note_text
        referral.updated_at = now
        record_request_event(
            db,
            referral_id=referral.id,
            event="reassigned",
            from_status=prior_status,
            to_status="sent_to_provider",
            actor_type="admin",
            actor_role="admin",
            actor_id=admin_subject,
            notes=note_text,
            metadata={
                "previous_provider_id": prior_provider_id,
                "new_provider_id": new_provider.id,
            },
        )
        record_audit_event(
            db,
            actor_id=admin_subject,
            action="reassign_request",
            target_type="referral",
            target_id=referral.id,
            notes=note_text,
            metadata={
                "previous_provider_id": prior_provider_id,
                "new_provider_id": new_provider.id,
            },
        )
        req_ref = referral.request_code or referral.tracking_code or referral.id
        if referral.family_auth0_subject:
            create_in_app_notification(
                db,
                recipient_subject=referral.family_auth0_subject,
                recipient_role="patient",
                notification_type="request_reassigned",
                title=f"Request {req_ref} reassigned",
                body=f"Your request was reassigned to {new_provider.name}.",
                resource_id=referral.id,
            )
        new_provider_subject = _approved_provider_subject(db, new_provider.id)
        if new_provider_subject:
            create_in_app_notification(
                db,
                recipient_subject=new_provider_subject,
                recipient_role="provider",
                notification_type="new_provider_referral",
                title=f"Assigned request {req_ref}",
                body="An administrator assigned a care request to your organization.",
                resource_id=referral.id,
            )
        patient_email = _resolve_patient_email(db, referral)
        if patient_email:
            with suppress(NotificationDeliveryError):
                enqueue_notification(
                    db,
                    settings=settings,
                    recipient=patient_email,
                    subject=f"Care request {req_ref} reassigned to {new_provider.name}",
                    text=f"Your care request {req_ref} has been reassigned to {new_provider.name}.",
                )
        new_provider_email = _resolve_provider_email(db, new_provider)
        if new_provider_email:
            with suppress(NotificationDeliveryError):
                notify_provider_of_new_request(
                    db,
                    settings=settings,
                    provider_email=new_provider_email,
                    provider_name=new_provider.name,
                    referral_id=req_ref,
                    family_name=referral.patient_name,
                    care_summary=referral.care_summary or "Reassigned family care request.",
                )
        if prior_status in ACTIVE_BOOKING_STATUSES and prior_provider_id != new_provider.id:
            waitlist_events = notify_next_waitlisted_user(
                db,
                settings=settings,
                provider_id=prior_provider_id,
                freed_start_date=referral.care_start_date,
                freed_end_date=referral.care_end_date,
            )
        if after_update is not None:
            after_update(referral, new_provider, now)

        result = serialize_care_request(db, referral, settings=settings)
        db.commit()
    publish_waitlist_notifications(waitlist_events)
    publish_admin_event(
        "request_admin_decided",
        {
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "provider_id": new_provider.id,
            "status": "sent_to_provider",
        },
    )
    if referral.family_auth0_subject:
        event_broker.publish_sync(
            event_type="request_admin_decided",
            data={
                "referral_id": referral.id,
                "request_code": referral.request_code,
                "provider_id": new_provider.id,
                "status": "sent_to_provider",
            },
            user_ids={referral.family_auth0_subject},
        )
    if new_provider_subject:
        event_payload = {
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "provider_id": new_provider.id,
            "status": "sent_to_provider",
        }
        event_broker.publish_sync(
            event_type="request_admin_decided",
            data=event_payload,
            user_ids={new_provider_subject},
        )
        event_broker.publish_sync(
            event_type="new_referral",
            data=event_payload,
            user_ids={new_provider_subject},
        )
    return result


@router.post("/{request_id}/reassign", response_model=CareRequestDetail)
def reassign_admin_request(
    request_id: str,
    payload: AdminRequestReassignPayload,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
) -> CareRequestDetail:
    """Reassign a care request to another active verified provider and send it."""
    return perform_admin_reassignment(
        db,
        request_id=request_id,
        target_provider_id=payload.provider_id,
        note=payload.note,
        admin_subject=admin.subject,
        settings=settings,
    )


def _close_booking_and_notify_waitlist(
    *,
    request_id: str,
    target_status: str,
    allowed_from: frozenset[str],
    note_text: str,
    db: Session,
    settings: Settings,
    admin: AuthPrincipal,
) -> CareRequestDetail:
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.status not in allowed_from:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot mark request as {target_status} while status is {referral.status}",
        )

    prior_status = referral.status
    now = datetime.now(UTC)
    referral.status = target_status
    referral.updated_at = now
    record_request_event(
        db,
        referral_id=referral.id,
        event=target_status,
        from_status=prior_status,
        to_status=target_status,
        actor_type="admin",
        actor_role="admin",
        actor_id=admin.subject,
        notes=note_text,
    )
    record_audit_event(
        db,
        actor_id=admin.subject,
        action=f"{target_status}_request",
        target_type="referral",
        target_id=referral.id,
        notes=note_text,
    )
    waitlist_events = (
        notify_next_waitlisted_user(
            db,
            settings=settings,
            provider_id=referral.provider_id,
            freed_start_date=referral.care_start_date,
            freed_end_date=referral.care_end_date,
        )
        if prior_status in ACTIVE_BOOKING_STATUSES
        else []
    )
    result = serialize_care_request(db, referral, settings=settings)
    db.commit()
    publish_waitlist_notifications(waitlist_events)
    publish_admin_event(
        "request_updated",
        {
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "status": target_status,
        },
    )
    return result


@router.post("/{request_id}/complete", response_model=CareRequestDetail)
def complete_admin_request(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
    payload: AdminRequestDecisionPayload | None = None,
) -> CareRequestDetail:
    """Mark an accepted care booking as completed and notify the next waitlisted family."""
    note = (payload.note.strip() if payload else "") or "Care booking marked completed."
    return _close_booking_and_notify_waitlist(
        request_id=request_id,
        target_status="completed",
        allowed_from=frozenset({"accepted_by_provider", "provider_accepted"}),
        note_text=note,
        db=db,
        settings=settings,
        admin=admin,
    )


@router.post("/{request_id}/cancel", response_model=CareRequestDetail)
def cancel_admin_request(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
    payload: AdminRequestDecisionPayload | None = None,
) -> CareRequestDetail:
    """Cancel an active care booking and notify the next waitlisted family."""
    note = (payload.note.strip() if payload else "") or "Care request cancelled by administrator."
    return _close_booking_and_notify_waitlist(
        request_id=request_id,
        target_status="cancelled",
        allowed_from=(_REASSIGNABLE_STATUSES | {"accepted_by_provider", "provider_accepted"}),
        note_text=note,
        db=db,
        settings=settings,
        admin=admin,
    )
