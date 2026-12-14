import re
from contextlib import suppress
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import (
    IntakeRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    RequestComplaintRecordORM,
    RequestEventRecordORM,
    SessionRecord,
    UserRecordORM,
)
from app.security.auth0 import (
    CREATE_CARE_REQUESTS,
    READ_OWN_CARE_REQUESTS,
    READ_PROVIDER_REFERRALS,
    VIEW_ADMIN_DASHBOARD,
    WITHDRAW_OWN_CARE_REQUESTS,
    AuthPrincipal,
    effective_roles,
    get_current_principal,
    require_permission,
)
from app.services.audit import record_audit_event
from app.services.availability import (
    ACTIVE_BOOKING_STATUSES,
    check_provider_availability,
    notify_next_waitlisted_user,
    publish_waitlist_notifications,
)
from app.services.complaints import (
    ComplaintDetail,
    has_open_complaint,
    is_request_complaint_eligible,
    serialize_complaint,
)
from app.services.events import event_broker, publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    enqueue_notification,
    notify_staff_of_referral,
    notify_users_with_roles,
)
from app.services.tracking import (
    generate_unique_request_code,
    generate_unique_tracking_code,
    record_request_event,
)

router = APIRouter(prefix="/requests", tags=["care requests"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

_PROVIDER_VISIBLE_STATUSES = frozenset(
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
_WITHDRAWABLE_STATUSES = frozenset(
    {
        "submitted",
        "seen_by_admin",
        "approved_by_admin",
        "sent_to_provider",
        "seen_by_provider",
        "pending_operator_review",
        "contacted_provider",
        "provider_assigned",
        "submitted_to_provider",
        "pending_provider_response",
    }
)
_ACCEPTED_STATUSES = frozenset({"accepted_by_provider", "provider_accepted", "accepted"})
_TERMINAL_STATUSES = frozenset(
    {
        "accepted_by_provider",
        "rejected_by_provider",
        "rejected_by_admin",
        "provider_accepted",
        "provider_declined",
        "provider_unavailable",
        "withdrawn",
        "cancelled",
        "completed",
    }
)


def _normalize_phone(value: str) -> str:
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


class CareRequestCreate(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    care_start_date: date
    care_end_date: date | None = None
    care_summary: str = Field(min_length=5, max_length=2000)
    consent_to_share: bool
    patient_name: str = Field(min_length=2, max_length=255)
    patient_phone: str = Field(min_length=10, max_length=32)
    patient_email: str | None = Field(default=None, max_length=320)
    session_id: str | None = Field(default=None, max_length=64)

    @field_validator("care_summary")
    @classmethod
    def validate_summary(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Provide a short care summary of at least 5 characters")
        return cleaned

    @field_validator("patient_name")
    @classmethod
    def validate_patient_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Provide the patient or contact name")
        return cleaned

    @field_validator("patient_phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return _normalize_phone(value)

    @field_validator("patient_email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", cleaned):
            raise ValueError("Provide a valid email address")
        return cleaned

    @model_validator(mode="after")
    def validate_dates_and_consent(self) -> "CareRequestCreate":
        if not self.consent_to_share:
            raise ValueError("Explicit consent to share information is required")
        if self.care_end_date is not None and self.care_end_date < self.care_start_date:
            raise ValueError("Care end date cannot be earlier than care start date")
        return self


class RequestEventOut(BaseModel):
    id: str
    event: str
    from_status: str | None
    to_status: str
    actor_role: str | None
    actor_id: str
    notes: str | None
    created_at: str


class CareRequestDetail(BaseModel):
    id: str
    request_code: str | None
    tracking_code: str | None
    provider_id: str
    provider_name: str | None
    provider_email: str | None = None
    status: str
    care_start_date: str | None = None
    care_end_date: str | None = None
    care_summary: str | None = None
    patient_name: str | None = None
    patient_phone: str | None = None
    patient_email: str | None = None
    availability_warning: str | None = None
    submitted_at: str
    updated_at: str
    responded_at: str | None = None
    seen_by_admin_at: str | None = None
    admin_decided_at: str | None = None
    admin_decision_reason: str | None = None
    seen_by_provider_at: str | None = None
    flagged_overdue_at: str | None = None
    can_withdraw: bool
    can_complain: bool
    events: list[RequestEventOut]


class ComplaintCreatePayload(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Provide a complaint explanation of at least 5 characters")
        return cleaned


def serialize_care_request(
    db: Session,
    referral: ReferralRecordORM,
    *,
    settings: Settings,
    availability_warning: str | None = None,
) -> CareRequestDetail:
    provider = db.get(ProviderRecordORM, referral.provider_id)
    contact = (provider.contact_json or {}) if provider is not None else {}
    events = (
        db.query(RequestEventRecordORM)
        .filter_by(referral_id=referral.id)
        .order_by(RequestEventRecordORM.created_at.asc())
        .all()
    )
    now = datetime.now(UTC)
    can_complain = is_request_complaint_eligible(db, referral, settings=settings, now=now)
    return CareRequestDetail(
        id=referral.id,
        request_code=referral.request_code,
        tracking_code=referral.tracking_code,
        provider_id=referral.provider_id,
        provider_name=provider.name if provider is not None else None,
        provider_email=contact.get("email"),
        status=referral.status,
        care_start_date=referral.care_start_date.isoformat() if referral.care_start_date else None,
        care_end_date=referral.care_end_date.isoformat() if referral.care_end_date else None,
        care_summary=referral.care_summary,
        patient_name=referral.patient_name,
        patient_phone=referral.patient_phone,
        patient_email=referral.patient_email,
        availability_warning=availability_warning,
        submitted_at=referral.created_at.isoformat(),
        updated_at=referral.updated_at.isoformat(),
        responded_at=referral.responded_at.isoformat() if referral.responded_at else None,
        seen_by_admin_at=referral.seen_by_admin_at.isoformat()
        if referral.seen_by_admin_at
        else None,
        admin_decided_at=referral.admin_decided_at.isoformat()
        if referral.admin_decided_at
        else None,
        admin_decision_reason=referral.admin_decision_reason,
        seen_by_provider_at=referral.seen_by_provider_at.isoformat()
        if referral.seen_by_provider_at
        else None,
        flagged_overdue_at=referral.flagged_overdue_at.isoformat()
        if referral.flagged_overdue_at
        else None,
        can_withdraw=referral.status in _WITHDRAWABLE_STATUSES,
        can_complain=can_complain,
        events=[
            RequestEventOut(
                id=ev.id,
                event=ev.event,
                from_status=ev.from_status,
                to_status=ev.to_status,
                actor_role=ev.actor_role or ev.actor_type,
                actor_id=ev.actor_id,
                notes=ev.notes,
                created_at=ev.created_at.isoformat(),
            )
            for ev in events
        ],
    )


def _is_admin_or_staff(principal: AuthPrincipal) -> bool:
    return bool(
        principal.permissions.intersection(
            {VIEW_ADMIN_DASHBOARD, "manage:referrals", "read:operator"}
        )
        or principal.roles.intersection({"admin", "staff"})
    )


def _provider_profile_ids_for_subject(db: Session, subject: str) -> set[str]:
    apps = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(auth0_subject=subject, status="approved")
        .all()
    )
    app_provider_ids = {row.provider_id for row in apps if row.provider_id}
    direct_providers = (
        db.query(ProviderRecordORM.id)
        .filter(
            ProviderRecordORM.user_id == subject,
            ProviderRecordORM.is_active.is_(True),
            ProviderRecordORM.verification_status == "verified",
        )
        .all()
    )
    return app_provider_ids | {row[0] for row in direct_providers}


@router.post("", response_model=CareRequestDetail, status_code=status.HTTP_201_CREATED)
def create_care_request(
    payload: CareRequestCreate,
    db: DbSession,
    settings: SettingsDep,
    patient: Annotated[AuthPrincipal, Depends(require_permission(CREATE_CARE_REQUESTS))],
) -> CareRequestDetail:
    """Create a patient-submitted care request for admin review with a permanent ZK request ID."""
    provider = db.get(ProviderRecordORM, payload.provider_id)
    allowed_statuses = (
        {"verified", "demo"}
        if (settings.public_demo_mode and not settings.is_real_deployment)
        else {"verified"}
    )
    if (
        provider is None
        or not provider.is_active
        or provider.verification_status not in allowed_statuses
    ):
        raise HTTPException(
            status_code=404,
            detail="Selected verified provider is unavailable",
        )

    user = db.get(UserRecordORM, patient.subject)
    resolved_email = payload.patient_email or (user.email if user is not None else None)

    session_id: str | None = None
    if payload.session_id:
        existing_session = db.get(SessionRecord, payload.session_id)
        if existing_session is not None:
            existing_ref = (
                db.query(ReferralRecordORM).filter_by(session_id=existing_session.id).one_or_none()
            )
            if existing_ref is None:
                session_id = existing_session.id

    if session_id is None:
        session = SessionRecord(
            status="active",
            current_state="REFERRAL_CONFIRMATION",
        )
        db.add(session)
        db.flush()
        db.add(
            IntakeRecordORM(
                session_id=session.id,
                completion_percent=100,
                current_state="REFERRAL_CONFIRMATION",
                structured_json={
                    "caller": {
                        "name": payload.patient_name,
                        "phone": payload.patient_phone,
                        "email": resolved_email,
                    },
                    "care_needs": {
                        "requested_care_types": [provider.provider_type],
                    },
                    "consent": {
                        "consent_to_contact": True,
                        "consent_to_store_information": True,
                        "consent_to_share_with_matched_providers": True,
                    },
                },
            )
        )
        session_id = session.id

    availability_warning: str | None = None
    if settings.enable_availability_checks:
        snap = check_provider_availability(
            db,
            provider=provider,
            start_date=payload.care_start_date,
            end_date=payload.care_end_date,
        )
        if not snap.is_available:
            until_label = snap.booked_until.isoformat() if snap.booked_until else "later dates"
            availability_warning = (
                f"Provider appears booked until {until_label}; you can still wait for admin review "
                "or join the waitlist."
            )

    now = datetime.now(UTC)
    target_status = "mock_complete" if settings.public_demo_mode else "submitted"
    request_code = generate_unique_request_code(db)
    tracking_code = generate_unique_tracking_code(db)

    referral = ReferralRecordORM(
        session_id=session_id,
        provider_id=provider.id,
        family_auth0_subject=patient.subject,
        tracking_code=tracking_code,
        request_code=request_code,
        care_start_date=payload.care_start_date,
        care_end_date=payload.care_end_date,
        care_summary=payload.care_summary,
        patient_name=payload.patient_name,
        patient_phone=payload.patient_phone,
        patient_email=resolved_email,
        status=target_status,
        share_consent_at=now,
        contact_verified_at=(
            now
            if (not settings.is_real_deployment or not settings.phone_verification_required)
            else None
        ),
        validation_snapshot={
            "patient_name": payload.patient_name,
            "patient_phone": payload.patient_phone,
            "patient_email": resolved_email,
            "care_start_date": payload.care_start_date.isoformat(),
            "care_end_date": payload.care_end_date.isoformat() if payload.care_end_date else None,
            "care_summary": payload.care_summary,
        },
    )
    db.add(referral)
    db.flush()

    record_request_event(
        db,
        referral_id=referral.id,
        event="submitted" if target_status == "submitted" else "family_submitted_demo",
        from_status=None,
        to_status=target_status,
        actor_type="patient",
        actor_role="patient",
        actor_id=patient.subject,
        notes=payload.care_summary,
    )

    if not settings.public_demo_mode:
        notify_users_with_roles(
            db,
            roles={"admin", "staff"},
            notification_type="request_created",
            title=f"New care request {request_code}",
            body=f"{payload.patient_name} submitted request {request_code} for {provider.name}.",
            resource_id=referral.id,
        )
        with suppress(NotificationDeliveryError):
            notify_staff_of_referral(db, settings=settings, referral_id=request_code)
        if resolved_email:
            with suppress(NotificationDeliveryError):
                enqueue_notification(
                    db,
                    settings=settings,
                    recipient=resolved_email,
                    subject=f"Care request {request_code} submitted",
                    text=(
                        f"Your care request {request_code} for {provider.name} was submitted "
                        "and is waiting for administrator verification."
                    ),
                )

    result = serialize_care_request(
        db,
        referral,
        settings=settings,
        availability_warning=availability_warning,
    )
    db.commit()

    if not settings.public_demo_mode:
        publish_admin_event(
            "request_created",
            {
                "referral_id": referral.id,
                "request_code": request_code,
                "tracking_code": tracking_code,
                "provider_id": provider.id,
                "status": target_status,
            },
        )
    return result


@router.get("/mine", response_model=list[CareRequestDetail])
def list_my_care_requests(
    db: DbSession,
    settings: SettingsDep,
    patient: Annotated[AuthPrincipal, Depends(require_permission(READ_OWN_CARE_REQUESTS))],
) -> list[CareRequestDetail]:
    """List care requests owned by the authenticated patient."""
    rows = (
        db.query(ReferralRecordORM)
        .filter(
            ReferralRecordORM.family_auth0_subject == patient.subject,
            ReferralRecordORM.status != "awaiting_confirmation",
        )
        .order_by(ReferralRecordORM.created_at.desc())
        .all()
    )
    return [serialize_care_request(db, row, settings=settings) for row in rows]


@router.get("/complaints/mine", response_model=list[ComplaintDetail])
def list_my_complaints(
    db: DbSession,
    patient: Annotated[AuthPrincipal, Depends(require_permission(READ_OWN_CARE_REQUESTS))],
) -> list[ComplaintDetail]:
    """List emergency complaints raised by the authenticated patient."""
    rows = (
        db.query(RequestComplaintRecordORM)
        .filter_by(user_subject=patient.subject)
        .order_by(RequestComplaintRecordORM.created_at.desc())
        .all()
    )
    return [serialize_complaint(db, row) for row in rows]


@router.get("/{request_id}", response_model=CareRequestDetail)
def read_care_request_detail(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
) -> CareRequestDetail:
    """Return full request details strictly enforced by ownership and role visibility."""
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")

    if _is_admin_or_staff(principal):
        return serialize_care_request(db, referral, settings=settings)

    roles = effective_roles(db, principal)
    if READ_PROVIDER_REFERRALS in principal.permissions or "provider" in roles:
        owned_ids = _provider_profile_ids_for_subject(db, principal.subject)
        if referral.provider_id in owned_ids and referral.status in _PROVIDER_VISIBLE_STATUSES:
            return serialize_care_request(db, referral, settings=settings)

    if referral.family_auth0_subject == principal.subject:
        return serialize_care_request(db, referral, settings=settings)

    raise HTTPException(status_code=403, detail="Insufficient permissions to view this request")


@router.post("/{request_id}/withdraw", response_model=CareRequestDetail)
def withdraw_care_request(
    request_id: str,
    db: DbSession,
    settings: SettingsDep,
    patient: Annotated[AuthPrincipal, Depends(require_permission(WITHDRAW_OWN_CARE_REQUESTS))],
) -> CareRequestDetail:
    """Withdraw a patient's own request before provider finalization."""
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.family_auth0_subject != patient.subject:
        raise HTTPException(status_code=403, detail="You can only withdraw your own care requests")
    if referral.status not in _WITHDRAWABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot withdraw request while status is {referral.status}",
        )

    prior_status = referral.status
    now = datetime.now(UTC)
    referral.status = "withdrawn"
    referral.updated_at = now
    record_request_event(
        db,
        referral_id=referral.id,
        event="withdrawn",
        from_status=prior_status,
        to_status="withdrawn",
        actor_type="patient",
        actor_role="patient",
        actor_id=patient.subject,
        notes="Patient withdrew the care request.",
    )
    notify_users_with_roles(
        db,
        roles={"admin", "staff"},
        notification_type="request_withdrawn",
        title=f"Request {referral.request_code or referral.tracking_code} withdrawn",
        body="Patient withdrew their care request.",
        resource_id=referral.id,
    )
    provider_app = None
    if prior_status in _PROVIDER_VISIBLE_STATUSES:
        provider_app = (
            db.query(ProviderApplicationRecordORM)
            .filter_by(provider_id=referral.provider_id, status="approved")
            .first()
        )
        if provider_app is not None:
            create_in_app_notification(
                db,
                recipient_subject=provider_app.auth0_subject,
                recipient_role="provider",
                notification_type="request_withdrawn",
                title=f"Request {referral.request_code or referral.tracking_code} withdrawn",
                body="The family withdrew this care request.",
                resource_id=referral.id,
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
        "request_withdrawn",
        {
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "status": "withdrawn",
        },
    )
    if provider_app is not None:
        event_broker.publish_sync(
            event_type="request_withdrawn",
            data={
                "referral_id": referral.id,
                "request_code": referral.request_code,
                "status": "withdrawn",
            },
            user_ids={provider_app.auth0_subject},
        )
    return result


@router.post(
    "/{request_id}/complaint",
    response_model=ComplaintDetail,
    status_code=status.HTTP_201_CREATED,
)
def raise_care_request_complaint(
    request_id: str,
    payload: ComplaintCreatePayload,
    db: DbSession,
    settings: SettingsDep,
    patient: Annotated[AuthPrincipal, Depends(require_permission(READ_OWN_CARE_REQUESTS))],
) -> ComplaintDetail:
    """Raise an emergency complaint on an unaccepted request after COMPLAINT_AFTER_HOURS."""
    referral = db.get(ReferralRecordORM, request_id)
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.family_auth0_subject != patient.subject:
        raise HTTPException(
            status_code=403, detail="You can only raise complaints for your own care requests"
        )
    if referral.status in (_ACCEPTED_STATUSES | _TERMINAL_STATUSES):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot raise a complaint while status is {referral.status}",
        )
    if referral.status == "complaint_raised" or has_open_complaint(db, referral.id):
        raise HTTPException(
            status_code=409,
            detail="An open complaint already exists for this care request",
        )

    now = datetime.now(UTC)
    if not is_request_complaint_eligible(db, referral, settings=settings, now=now):
        raise HTTPException(
            status_code=409,
            detail=(
                "Emergency complaints can only be raised "
                f"{settings.complaint_after_hours} hours after request submission"
            ),
        )

    prior_status = referral.status
    complaint = RequestComplaintRecordORM(
        referral_id=referral.id,
        user_subject=patient.subject,
        reason=payload.reason,
        status="open",
    )
    db.add(complaint)
    db.flush()

    referral.status = "complaint_raised"
    referral.updated_at = now
    req_ref = referral.request_code or referral.tracking_code or referral.id
    record_request_event(
        db,
        referral_id=referral.id,
        event="complaint_raised",
        from_status=prior_status,
        to_status="complaint_raised",
        actor_type="patient",
        actor_role="patient",
        actor_id=patient.subject,
        notes=payload.reason,
        metadata={"complaint_id": complaint.id},
    )
    record_audit_event(
        db,
        actor_id=patient.subject,
        action="raise_complaint",
        target_type="complaint",
        target_id=complaint.id,
        notes=payload.reason,
        metadata={"referral_id": referral.id, "request_code": referral.request_code},
    )
    notify_users_with_roles(
        db,
        roles={"admin", "staff"},
        notification_type="complaint_raised",
        title=f"Emergency complaint on {req_ref}",
        body=payload.reason[:200],
        resource_id=complaint.id,
    )
    if settings.staff_notification_email:
        with suppress(NotificationDeliveryError):
            enqueue_notification(
                db,
                settings=settings,
                recipient=settings.staff_notification_email,
                subject=f"Emergency complaint raised for {req_ref}",
                text=f"Patient raised an emergency complaint for {req_ref}:\n\n{payload.reason}",
            )

    result = serialize_complaint(db, complaint, referral=referral)
    db.commit()
    publish_admin_event(
        "complaint_raised",
        {
            "complaint_id": complaint.id,
            "referral_id": referral.id,
            "request_code": referral.request_code,
            "provider_id": referral.provider_id,
            "status": "open",
        },
    )
    return result
