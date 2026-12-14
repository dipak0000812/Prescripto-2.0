import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.pagination import paginated_payload
from app.api.provider_schemas import (
    ProviderApplicationReject,
    ProviderApplicationResponse,
    ProviderApplicationReview,
    ProviderApplicationSubmission,
    ProviderDeactivationRequest,
    ProviderListingResponse,
    ProviderProfileSubmission,
)
from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ProviderAuditEventORM,
    ProviderRecordORM,
    UserRecordORM,
)
from app.models.provider import ProviderRecord, ProviderReferral
from app.security.auth0 import AuthPrincipal, require_permission
from app.services.audit import record_audit_event
from app.services.availability import check_provider_availability
from app.services.events import event_broker, publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    notify_new_provider_application,
    notify_provider_application_decision,
)

DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
ApplicantDep = Annotated[AuthPrincipal, Depends(require_permission("submit:provider_application"))]
ProviderManagerDep = Annotated[AuthPrincipal, Depends(require_permission("manage:providers"))]

router = APIRouter(prefix="/provider-applications", tags=["provider applications"])
providers_router = APIRouter(prefix="/providers", tags=["providers"])
admin_router = APIRouter(
    prefix="/admin",
    tags=["provider administration"],
    dependencies=[Depends(require_permission("manage:providers"))],
)


def _application_response(
    application: ProviderApplicationRecordORM,
) -> ProviderApplicationResponse:
    return ProviderApplicationResponse(
        id=application.id,
        organization_name=application.organization_name,
        contact_name=application.contact_name,
        contact_email=application.contact_email,
        contact_phone=application.contact_phone,
        website=application.website,
        license_number=application.license_number,
        license_authority=application.license_authority,
        profile=ProviderProfileSubmission.model_validate(application.profile_json),
        status=application.status,
        review_notes=application.review_notes,
        rejection_reason=application.review_notes if application.status == "rejected" else None,
        reviewed_by=application.reviewed_by,
        reviewed_at=application.reviewed_at.isoformat() if application.reviewed_at else None,
        provider_id=application.provider_id,
        created_at=application.created_at.isoformat(),
        updated_at=application.updated_at.isoformat() if application.updated_at else None,
    )


def _to_verified_provider(
    application: ProviderApplicationRecordORM,
    *,
    provider_id: str,
    is_demo: bool = False,
) -> ProviderRecord:
    profile = ProviderProfileSubmission.model_validate(application.profile_json)
    return ProviderRecord(
        id=provider_id,
        name=application.organization_name,
        provider_type=profile.provider_type,
        address=profile.address,
        service_area_km=profile.service_area_km,
        care_levels=profile.care_levels,
        supports=profile.supports,
        pricing=profile.pricing,
        payment_options=profile.payment_options,
        languages=profile.languages,
        amenities=profile.amenities,
        availability=profile.availability,
        referral=ProviderReferral(eligible=True, estimated_bounty=0),
        quality={
            "rating": 0.0,
            "review_count": 0,
            "license_status": "demo_not_verified" if is_demo else "manually_verified",
        },
        notes=profile.notes,
    )


@router.post("", response_model=ProviderApplicationResponse, status_code=201)
@providers_router.post("", response_model=ProviderApplicationResponse, status_code=201)
def submit_provider_application(
    payload: ProviderApplicationSubmission,
    db: DbSession,
    applicant: ApplicantDep,
    settings: SettingsDep,
) -> ProviderApplicationResponse:
    existing = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(auth0_subject=applicant.subject, status="pending_review")
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="You already have a provider application awaiting review",
        )

    application = ProviderApplicationRecordORM(
        auth0_subject=applicant.subject,
        organization_name=payload.organization_name.strip(),
        contact_name=payload.contact_name.strip(),
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
        website=payload.website,
        license_number=payload.license_number.strip(),
        license_authority=payload.license_authority.strip(),
        profile_json=payload.profile.model_dump(mode="json"),
        status="pending_review",
    )
    db.add(application)
    db.flush()
    record_audit_event(
        db,
        actor_id=applicant.subject,
        action="submit_application",
        target_type="provider_application",
        target_id=application.id,
        notes=application.organization_name,
    )
    try:
        notify_new_provider_application(
            db,
            settings=settings,
            applicant_email=application.contact_email,
            organization_name=application.organization_name,
            application_id=application.id,
        )
    except NotificationDeliveryError as exc:
        raise HTTPException(
            status_code=503,
            detail="Provider application notifications are not configured",
        ) from exc
    db.commit()
    publish_admin_event(
        "application_submitted",
        {
            "application_id": application.id,
            "organization_name": application.organization_name,
            "status": application.status,
        },
    )
    return _application_response(application)


@router.get("/mine", response_model=list[ProviderApplicationResponse])
@providers_router.get("/mine", response_model=list[ProviderApplicationResponse])
def list_my_provider_applications(
    db: DbSession,
    applicant: ApplicantDep,
) -> list[ProviderApplicationResponse]:
    applications = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(auth0_subject=applicant.subject)
        .order_by(ProviderApplicationRecordORM.created_at.desc())
        .all()
    )
    return [_application_response(application) for application in applications]


@admin_router.get("/provider-applications")
def list_provider_applications(
    db: DbSession,
    response: Response,
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    query = db.query(ProviderApplicationRecordORM)
    clean_status = (status or "").strip()
    if clean_status and clean_status != "all":
        if clean_status not in {"pending_review", "approved", "rejected"}:
            raise HTTPException(status_code=422, detail="Invalid application status")
        query = query.filter_by(status=clean_status)
    clean_q = (q or "").strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        query = query.filter(
            or_(
                ProviderApplicationRecordORM.organization_name.ilike(pattern),
                ProviderApplicationRecordORM.contact_name.ilike(pattern),
                ProviderApplicationRecordORM.contact_email.ilike(pattern),
                ProviderApplicationRecordORM.license_number.ilike(pattern),
            )
        )
    applications = query.order_by(ProviderApplicationRecordORM.created_at.desc()).all()
    items = [_application_response(application) for application in applications]
    response.headers["X-Total-Count"] = str(len(items))
    if page is not None:
        return paginated_payload(items, page=page, page_size=page_size)
    return items


@admin_router.get(
    "/provider-applications/{application_id}",
    response_model=ProviderApplicationResponse,
)
def get_provider_application(
    application_id: str,
    db: DbSession,
) -> ProviderApplicationResponse:
    application = db.get(ProviderApplicationRecordORM, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Provider application not found")
    return _application_response(application)


@admin_router.post(
    "/provider-applications/{application_id}/approve",
    response_model=ProviderApplicationResponse,
)
def approve_provider_application(
    application_id: str,
    payload: ProviderApplicationReview,
    db: DbSession,
    reviewer: ProviderManagerDep,
    settings: SettingsDep,
) -> ProviderApplicationResponse:
    application = db.get(ProviderApplicationRecordORM, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Provider application not found")
    if application.status != "pending_review":
        raise HTTPException(status_code=409, detail="Application is no longer pending review")
    if application.auth0_subject == reviewer.subject:
        raise HTTPException(
            status_code=403,
            detail="You cannot approve your own provider application",
        )

    provider_id = f"prov_{uuid.uuid4().hex[:20]}"
    is_demo = settings.public_demo_mode
    provider = _to_verified_provider(
        application,
        provider_id=provider_id,
        is_demo=is_demo,
    )
    now = datetime.now(UTC)
    approval_note = payload.verification_notes.strip() or "Approved by administrator."
    provider_row = ProviderRecordORM(
        id=provider.id,
        name=provider.name,
        provider_type=provider.provider_type,
        payload_json=provider.model_dump(mode="json"),
        verification_status="demo" if is_demo else "verified",
        is_active=True,
        user_id=application.auth0_subject,
        application_id=application.id,
        contact_json={
            "name": application.contact_name,
            "email": application.contact_email,
            "phone": application.contact_phone,
            "website": application.website,
            "license_number": application.license_number,
            "license_authority": application.license_authority,
        },
        verified_at=None if is_demo else now,
        verified_by=None if is_demo else reviewer.subject,
        created_at=now,
    )
    db.add(provider_row)
    db.add(
        ProviderAuditEventORM(
            provider_id=provider.id,
            event="demo_application_approved" if is_demo else "approved",
            actor_id=reviewer.subject,
            notes=approval_note,
        )
    )
    application.status = "approved"
    application.review_notes = approval_note
    application.reviewed_by = reviewer.subject
    application.reviewed_at = now
    application.provider_id = provider.id
    applicant_user = db.get(UserRecordORM, application.auth0_subject)
    if applicant_user is not None:
        roles = list(applicant_user.roles_json or [])
        if "provider" not in roles:
            roles.append("provider")
            applicant_user.roles_json = roles
            applicant_user.updated_at = now
    record_audit_event(
        db,
        actor_id=reviewer.subject,
        action="approve_application",
        target_type="provider_application",
        target_id=application.id,
        notes=approval_note,
        metadata={"provider_id": provider.id, "is_demo": is_demo},
    )
    db.flush()
    try:
        notify_provider_application_decision(
            db,
            settings=settings,
            applicant_subject=application.auth0_subject,
            applicant_email=application.contact_email,
            organization_name=application.organization_name,
            approved=not is_demo,
        )
    except NotificationDeliveryError as exc:
        raise HTTPException(
            status_code=503,
            detail="Provider application notifications are not configured",
        ) from exc
    db.commit()
    event_broker.publish_sync(
        event_type="application_decided",
        data={
            "application_id": application.id,
            "provider_id": provider.id,
            "organization_name": application.organization_name,
            "status": "approved",
            "review_notes": approval_note,
            "reviewed_at": now.isoformat(),
        },
        roles={"admin", "staff"},
        user_ids={application.auth0_subject},
    )
    return _application_response(application)


@admin_router.post(
    "/provider-applications/{application_id}/reject",
    response_model=ProviderApplicationResponse,
)
def reject_provider_application(
    application_id: str,
    payload: ProviderApplicationReject,
    db: DbSession,
    reviewer: ProviderManagerDep,
    settings: SettingsDep,
) -> ProviderApplicationResponse:
    application = db.get(ProviderApplicationRecordORM, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Provider application not found")
    if application.status != "pending_review":
        raise HTTPException(status_code=409, detail="Application is no longer pending review")

    reason = payload.reason.strip()
    now = datetime.now(UTC)
    application.status = "rejected"
    application.review_notes = reason
    application.reviewed_by = reviewer.subject
    application.reviewed_at = now
    record_audit_event(
        db,
        actor_id=reviewer.subject,
        action="reject_application",
        target_type="provider_application",
        target_id=application.id,
        notes=reason,
    )
    db.flush()
    try:
        notify_provider_application_decision(
            db,
            settings=settings,
            applicant_subject=application.auth0_subject,
            applicant_email=application.contact_email,
            organization_name=application.organization_name,
            approved=False,
            reason=reason,
        )
    except NotificationDeliveryError as exc:
        raise HTTPException(
            status_code=503,
            detail="Provider application notifications are not configured",
        ) from exc
    db.commit()
    event_broker.publish_sync(
        event_type="application_decided",
        data={
            "application_id": application.id,
            "organization_name": application.organization_name,
            "status": "rejected",
            "rejection_reason": reason,
            "reviewed_at": now.isoformat(),
        },
        roles={"admin", "staff"},
        user_ids={application.auth0_subject},
    )
    return _application_response(application)


@admin_router.get("/providers", response_model=list[ProviderListingResponse])
def list_verified_providers(
    db: DbSession,
    settings: SettingsDep,
) -> list[ProviderListingResponse]:
    providers = (
        db.query(ProviderRecordORM)
        .filter(
            ProviderRecordORM.verification_status.in_(
                ("verified", "demo") if settings.public_demo_mode else ("verified",)
            )
        )
        .order_by(ProviderRecordORM.name.asc())
        .all()
    )
    return [_provider_listing_response(row) for row in providers]


def _provider_listing_response(row: ProviderRecordORM) -> ProviderListingResponse:
    profile = ProviderRecord.model_validate(row.payload_json)
    contact = row.contact_json or {}
    return ProviderListingResponse(
        id=row.id,
        name=row.name,
        provider_type=row.provider_type,
        city=profile.address.city,
        state=profile.address.state,
        postal_code=profile.address.postal_code,
        contact_phone=contact.get("phone", ""),
        contact_email=contact.get("email", ""),
        website=contact.get("website"),
        verification_status=row.verification_status,
        verified_at=row.verified_at.isoformat() if row.verified_at else None,
        is_active=row.is_active,
    )


@admin_router.post(
    "/providers/{provider_id}/deactivate",
    response_model=ProviderListingResponse,
)
def deactivate_provider(
    provider_id: str,
    payload: ProviderDeactivationRequest,
    db: DbSession,
    reviewer: ProviderManagerDep,
) -> ProviderListingResponse:
    provider = db.get(ProviderRecordORM, provider_id)
    if provider is None or provider.verification_status != "verified":
        raise HTTPException(status_code=404, detail="Verified provider not found")
    if not provider.is_active:
        raise HTTPException(status_code=409, detail="Provider listing is already inactive")
    provider.is_active = False
    db.add(
        ProviderAuditEventORM(
            provider_id=provider.id,
            event="deactivated",
            actor_id=reviewer.subject,
            notes=payload.reason.strip(),
        )
    )
    db.flush()
    return _provider_listing_response(provider)


class PublicProviderResponse(BaseModel):
    id: str
    name: str
    provider_type: str
    bio: str | None
    city: str
    state: str
    postal_code: str
    street: str | None = None
    address: dict[str, str | None]
    service_area_km: float
    service_areas: list[str]
    care_levels: list[str]
    supports: dict[str, bool]
    pricing: dict[str, int]
    payment_options: list[str]
    languages: list[str]
    amenities: list[str]
    availability: dict[str, str | None]
    verified: bool
    verified_badge: bool
    verified_at: str | None = None
    verification_status: str
    contact_email: str | None = None
    website: str | None = None
    capacity: int
    active_bookings: int
    availability_status: str
    booked_until: str | None = None
    notes: str | None = None


def _public_provider_payload(
    db: Session,
    row: ProviderRecordORM,
    *,
    settings: Settings,
    start_date: date,
    end_date: date | None,
) -> PublicProviderResponse:
    profile = ProviderRecord.model_validate(row.payload_json)
    contact = row.contact_json or {}
    if settings.enable_availability_checks:
        availability = check_provider_availability(
            db,
            provider=row,
            start_date=start_date,
            end_date=end_date,
        )
        avail_status = availability.availability_status
        booked_until = availability.booked_until.isoformat() if availability.booked_until else None
        active_bookings = availability.active_bookings
        capacity = availability.capacity
    else:
        avail_status = "available"
        booked_until = None
        active_bookings = 0
        capacity = max(1, int(row.capacity or 1))
    areas = list(row.service_areas_json or ([profile.address.city] if profile.address.city else []))
    is_verified = row.verification_status == "verified"
    return PublicProviderResponse(
        id=row.id,
        name=row.name,
        provider_type=row.provider_type,
        bio=row.bio or profile.notes,
        city=profile.address.city,
        state=profile.address.state,
        postal_code=profile.address.postal_code,
        street=profile.address.street,
        address={
            "street": profile.address.street,
            "city": profile.address.city,
            "state": profile.address.state,
            "postal_code": profile.address.postal_code,
        },
        service_area_km=profile.service_area_km,
        service_areas=areas,
        care_levels=profile.care_levels,
        supports=profile.supports.model_dump(mode="json"),
        pricing=profile.pricing.model_dump(mode="json"),
        payment_options=profile.payment_options,
        languages=profile.languages,
        amenities=profile.amenities,
        availability=profile.availability.model_dump(mode="json"),
        verified=is_verified,
        verified_badge=is_verified,
        verified_at=row.verified_at.isoformat() if row.verified_at else None,
        verification_status=row.verification_status,
        contact_email=contact.get("email") if is_verified else None,
        website=contact.get("website"),
        capacity=capacity,
        active_bookings=active_bookings,
        availability_status=avail_status,
        booked_until=booked_until,
        notes=profile.notes,
    )


@providers_router.get("/public", response_model=list[PublicProviderResponse])
def list_public_providers(
    db: DbSession,
    settings: SettingsDep,
    q: Annotated[str | None, Query()] = None,
    city: Annotated[str | None, Query()] = None,
    care_type: Annotated[str | None, Query()] = None,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
) -> list[PublicProviderResponse]:
    """Search active verified providers publicly (plus evaluation demo listings when enabled)."""
    allowed_statuses = (
        ("verified", "demo")
        if (settings.public_demo_mode and not settings.is_real_deployment)
        else ("verified",)
    )
    rows = (
        db.query(ProviderRecordORM)
        .filter(
            ProviderRecordORM.is_active.is_(True),
            ProviderRecordORM.verification_status.in_(allowed_statuses),
        )
        .order_by(ProviderRecordORM.name.asc())
        .all()
    )
    target_start = start_date or datetime.now(UTC).date()
    target_end = end_date or target_start
    clean_q = (q or "").strip().lower()
    clean_city = (city or "").strip().lower()
    clean_care_type = (care_type or "").strip().lower()

    results: list[PublicProviderResponse] = []
    for row in rows:
        item = _public_provider_payload(
            db,
            row,
            settings=settings,
            start_date=target_start,
            end_date=target_end,
        )
        if (
            clean_city
            and clean_city not in item.city.lower()
            and not any(clean_city in area.lower() for area in item.service_areas)
        ):
            continue
        if clean_care_type and clean_care_type != item.provider_type.lower():
            continue
        if clean_q:
            haystack = " ".join(
                [
                    item.name,
                    item.bio or "",
                    item.city,
                    item.state,
                    item.postal_code,
                    item.provider_type,
                    *item.service_areas,
                    *item.care_levels,
                ]
            ).lower()
            if clean_q not in haystack:
                continue
        results.append(item)
    return results


@providers_router.get("/{provider_id}/public", response_model=PublicProviderResponse)
def read_public_provider_profile(
    provider_id: str,
    db: DbSession,
    settings: SettingsDep,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
) -> PublicProviderResponse:
    """Read a verified public provider profile, services, contact email, and availability."""
    allowed_statuses = (
        {"verified", "demo"}
        if (settings.public_demo_mode and not settings.is_real_deployment)
        else {"verified"}
    )
    row = db.get(ProviderRecordORM, provider_id)
    if row is None or not row.is_active or row.verification_status not in allowed_statuses:
        raise HTTPException(status_code=404, detail="Provider not found")
    target_start = start_date or datetime.now(UTC).date()
    target_end = end_date or target_start
    return _public_provider_payload(
        db,
        row,
        settings=settings,
        start_date=target_start,
        end_date=target_end,
    )
