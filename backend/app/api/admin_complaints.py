from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_

from app.api.admin_requests import (
    AdminMutatorDep,
    AdminReaderDep,
    DbSession,
    SettingsDep,
    perform_admin_reassignment,
)
from app.api.pagination import paginated_payload
from app.db.tables import (
    ProviderRecordORM,
    ReferralRecordORM,
    RequestComplaintRecordORM,
    UserRecordORM,
)
from app.services.audit import record_audit_event
from app.services.complaints import ComplaintDetail, serialize_complaint
from app.services.events import event_broker, publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    enqueue_notification,
)
from app.services.tracking import record_request_event

router = APIRouter(prefix="/admin/complaints", tags=["admin complaints"])
_ALLOWED_COMPLAINT_FILTERS = frozenset({"all", "open", "resolved", "closed"})


class ComplaintReassignPayload(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=2000)
    resolve: bool = False


class ComplaintContactPayload(BaseModel):
    message: str = Field(min_length=3, max_length=2000)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Contact message must be at least 3 characters")
        return cleaned


class ComplaintResolvePayload(BaseModel):
    note: str = Field(min_length=3, max_length=2000)
    status: Literal["resolved", "closed"] = "resolved"

    @field_validator("note")
    @classmethod
    def validate_note(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Resolution note must be at least 3 characters")
        return cleaned


def _get_complaint_or_404(db: DbSession, complaint_id: str) -> RequestComplaintRecordORM:
    complaint = db.get(RequestComplaintRecordORM, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")
    return complaint


@router.get("")
def list_admin_complaints(
    db: DbSession,
    response: Response,
    _admin: AdminReaderDep,
    status: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    page: Annotated[int | None, Query(ge=1)] = None,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """List emergency complaints for administrators with filtering and pagination."""
    clean_status = (status or "").strip()
    if clean_status and clean_status not in _ALLOWED_COMPLAINT_FILTERS:
        raise HTTPException(status_code=422, detail="Invalid complaint status filter")

    query = db.query(RequestComplaintRecordORM)
    if clean_status and clean_status != "all":
        query = query.filter(RequestComplaintRecordORM.status == clean_status)

    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        matching_ref_ids = [
            ref_id
            for (ref_id,) in db.query(ReferralRecordORM.id)
            .outerjoin(ProviderRecordORM, ReferralRecordORM.provider_id == ProviderRecordORM.id)
            .filter(
                or_(
                    ReferralRecordORM.request_code.ilike(pattern),
                    ReferralRecordORM.tracking_code.ilike(pattern),
                    ReferralRecordORM.patient_name.ilike(pattern),
                    ReferralRecordORM.patient_email.ilike(pattern),
                    ProviderRecordORM.name.ilike(pattern),
                )
            )
            .all()
        ]
        if matching_ref_ids:
            query = query.filter(
                or_(
                    RequestComplaintRecordORM.reason.ilike(pattern),
                    RequestComplaintRecordORM.resolution_note.ilike(pattern),
                    RequestComplaintRecordORM.referral_id.in_(matching_ref_ids),
                )
            )
        else:
            query = query.filter(
                or_(
                    RequestComplaintRecordORM.reason.ilike(pattern),
                    RequestComplaintRecordORM.resolution_note.ilike(pattern),
                )
            )

    rows = query.order_by(RequestComplaintRecordORM.created_at.desc()).all()
    items = [serialize_complaint(db, row) for row in rows]
    response.headers["X-Total-Count"] = str(len(items))
    if page is not None:
        return paginated_payload(items, page=page, page_size=page_size)
    return items


@router.get("/{complaint_id}", response_model=ComplaintDetail)
def get_admin_complaint_detail(
    complaint_id: str,
    db: DbSession,
    _admin: AdminReaderDep,
) -> ComplaintDetail:
    """Return full details of a single complaint."""
    complaint = _get_complaint_or_404(db, complaint_id)
    return serialize_complaint(db, complaint)


@router.post("/{complaint_id}/reassign", response_model=ComplaintDetail)
def reassign_complaint_provider(
    complaint_id: str,
    payload: ComplaintReassignPayload,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
) -> ComplaintDetail:
    """Reassign the care request referenced by a complaint to another verified provider."""
    complaint = _get_complaint_or_404(db, complaint_id)
    if complaint.status in {"resolved", "closed"}:
        raise HTTPException(
            status_code=409,
            detail="Cannot reassign a complaint that has already been closed",
        )

    def _update_complaint(
        _referral: ReferralRecordORM, new_provider: ProviderRecordORM, now: datetime
    ) -> None:
        refreshed_complaint = _get_complaint_or_404(db, complaint_id)
        refreshed_complaint.reassigned_provider_id = new_provider.id
        refreshed_complaint.updated_at = now
        if payload.resolve:
            note_text = payload.note.strip() or f"Reassigned to {new_provider.name}."
            refreshed_complaint.status = "resolved"
            refreshed_complaint.resolution_note = note_text
            refreshed_complaint.resolved_by = admin.subject
            refreshed_complaint.resolved_at = now

    perform_admin_reassignment(
        db,
        request_id=complaint.referral_id,
        target_provider_id=payload.provider_id,
        note=payload.note,
        admin_subject=admin.subject,
        settings=settings,
        after_update=_update_complaint,
    )
    updated = _get_complaint_or_404(db, complaint_id)
    return serialize_complaint(db, updated)


@router.post("/{complaint_id}/contact", response_model=ComplaintDetail)
def contact_complaint_user(
    complaint_id: str,
    payload: ComplaintContactPayload,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
) -> ComplaintDetail:
    """Send an administrator follow-up notification/message to the complaining patient."""
    complaint = _get_complaint_or_404(db, complaint_id)
    referral = db.get(ReferralRecordORM, complaint.referral_id)
    req_ref = (
        (referral.request_code or referral.tracking_code or referral.id)
        if referral is not None
        else complaint.referral_id
    )
    now = datetime.now(UTC)
    complaint.updated_at = now

    recipient_subject = (
        referral.family_auth0_subject if referral and referral.family_auth0_subject else None
    ) or complaint.user_subject
    create_in_app_notification(
        db,
        recipient_subject=recipient_subject,
        recipient_role="patient",
        notification_type="complaint_message",
        title=f"Coordinator message on {req_ref}",
        body=payload.message,
        resource_id=complaint.referral_id,
    )
    if referral is not None:
        record_request_event(
            db,
            referral_id=referral.id,
            event="complaint_user_contacted",
            from_status=referral.status,
            to_status=referral.status,
            actor_type="admin",
            actor_role="admin",
            actor_id=admin.subject,
            notes=payload.message,
            metadata={"complaint_id": complaint.id},
        )
    record_audit_event(
        db,
        actor_id=admin.subject,
        action="contact_complaint_user",
        target_type="complaint",
        target_id=complaint.id,
        notes=payload.message,
        metadata={"referral_id": complaint.referral_id},
    )

    patient_email = referral.patient_email if referral is not None else None
    if not patient_email:
        user = db.get(UserRecordORM, recipient_subject)
        patient_email = user.email if user is not None else None
    if patient_email:
        with suppress(NotificationDeliveryError):
            enqueue_notification(
                db,
                settings=settings,
                recipient=patient_email,
                subject=f"Update on your Zenkai care request {req_ref}",
                text=payload.message,
            )

    result = serialize_complaint(db, complaint, referral=referral)
    db.commit()
    event_broker.publish_sync(
        event_type="complaint_message",
        data={
            "complaint_id": complaint.id,
            "referral_id": complaint.referral_id,
            "request_code": result.request_code,
            "message": payload.message,
        },
        user_ids={recipient_subject},
    )
    return result


@router.post("/{complaint_id}/resolve", response_model=ComplaintDetail)
def resolve_admin_complaint(
    complaint_id: str,
    payload: ComplaintResolvePayload,
    db: DbSession,
    settings: SettingsDep,
    admin: AdminMutatorDep,
) -> ComplaintDetail:
    """Resolve or close an open complaint with a mandatory administrator note."""
    complaint = _get_complaint_or_404(db, complaint_id)
    if complaint.status in {"resolved", "closed"}:
        raise HTTPException(
            status_code=409,
            detail=f"Complaint has already been {complaint.status}",
        )

    referral = db.get(ReferralRecordORM, complaint.referral_id)
    req_ref = (
        (referral.request_code or referral.tracking_code or referral.id)
        if referral is not None
        else complaint.referral_id
    )
    now = datetime.now(UTC)
    complaint.status = payload.status
    complaint.resolution_note = payload.note
    complaint.resolved_by = admin.subject
    complaint.resolved_at = now
    complaint.updated_at = now

    recipient_subject = (
        referral.family_auth0_subject if referral and referral.family_auth0_subject else None
    ) or complaint.user_subject
    create_in_app_notification(
        db,
        recipient_subject=recipient_subject,
        recipient_role="patient",
        notification_type="complaint_resolved",
        title=f"Complaint {payload.status} for {req_ref}",
        body=payload.note,
        resource_id=complaint.referral_id,
    )
    if referral is not None:
        record_request_event(
            db,
            referral_id=referral.id,
            event="complaint_resolved",
            from_status=referral.status,
            to_status=referral.status,
            actor_type="admin",
            actor_role="admin",
            actor_id=admin.subject,
            notes=payload.note,
            metadata={"complaint_id": complaint.id, "status": payload.status},
        )
    record_audit_event(
        db,
        actor_id=admin.subject,
        action="resolve_complaint",
        target_type="complaint",
        target_id=complaint.id,
        notes=payload.note,
        metadata={"referral_id": complaint.referral_id, "status": payload.status},
    )

    patient_email = referral.patient_email if referral is not None else None
    if not patient_email:
        user = db.get(UserRecordORM, recipient_subject)
        patient_email = user.email if user is not None else None
    if patient_email:
        with suppress(NotificationDeliveryError):
            enqueue_notification(
                db,
                settings=settings,
                recipient=patient_email,
                subject=f"Your complaint for {req_ref} has been {payload.status}",
                text=f"Resolution note: {payload.note}",
            )

    result = serialize_complaint(db, complaint, referral=referral)
    db.commit()
    publish_admin_event(
        "complaint_resolved",
        {
            "complaint_id": complaint.id,
            "referral_id": complaint.referral_id,
            "request_code": result.request_code,
            "status": payload.status,
        },
    )
    event_broker.publish_sync(
        event_type="complaint_resolved",
        data={
            "complaint_id": complaint.id,
            "referral_id": complaint.referral_id,
            "request_code": result.request_code,
            "status": payload.status,
            "note": payload.note,
        },
        user_ids={recipient_subject},
    )
    return result
