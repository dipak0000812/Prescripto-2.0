import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.schemas import UserProviderRequestRequest, UserProviderRequestResponse
from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    SessionRecord,
)
from app.models.intake import IntakeRecord
from app.security.auth0 import (
    READ_OWN_CARE_REQUESTS,
    WITHDRAW_OWN_CARE_REQUESTS,
    AuthPrincipal,
    require_permission,
)
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    notify_provider_of_new_request,
)

router = APIRouter(prefix="/family/requests", tags=["family care requests"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

logger = logging.getLogger(__name__)


class FamilyCareRequestItem(BaseModel):
    reference_id: str
    provider_id: str
    provider_name: str | None
    status: str
    submitted_at: str
    updated_at: str


def _request_item(db: Session, referral: ReferralRecordORM) -> FamilyCareRequestItem:
    provider = db.get(ProviderRecordORM, referral.provider_id)
    return FamilyCareRequestItem(
        reference_id=referral.id,
        provider_id=referral.provider_id,
        provider_name=provider.name if provider is not None else None,
        status=referral.status,
        submitted_at=referral.created_at.isoformat(),
        updated_at=referral.updated_at.isoformat(),
    )


@router.get("", response_model=list[FamilyCareRequestItem])
def list_family_requests(
    db: DbSession,
    family: Annotated[AuthPrincipal, Depends(require_permission(READ_OWN_CARE_REQUESTS))],
) -> list[FamilyCareRequestItem]:
    referrals = (
        db.query(ReferralRecordORM)
        .filter_by(family_auth0_subject=family.subject)
        .order_by(ReferralRecordORM.created_at.desc())
        .all()
    )
    return [_request_item(db, referral) for referral in referrals]


@router.get("/{reference_id}", response_model=FamilyCareRequestItem)
def read_family_request(
    reference_id: str,
    db: DbSession,
    family: Annotated[AuthPrincipal, Depends(require_permission(READ_OWN_CARE_REQUESTS))],
) -> FamilyCareRequestItem:
    referral = (
        db.query(ReferralRecordORM)
        .filter_by(id=reference_id, family_auth0_subject=family.subject)
        .one_or_none()
    )
    if referral is None:
        raise HTTPException(status_code=404, detail="Care request not found")
    return _request_item(db, referral)


@router.post("/{reference_id}/withdraw", response_model=FamilyCareRequestItem)
def withdraw_family_request(
    reference_id: str,
    db: DbSession,
    family: Annotated[AuthPrincipal, Depends(require_permission(WITHDRAW_OWN_CARE_REQUESTS))],
) -> FamilyCareRequestItem:
    referral = (
        db.query(ReferralRecordORM)
        .filter_by(id=reference_id, family_auth0_subject=family.subject)
        .one_or_none()
    )
    if referral is None:
        raise HTTPException(status_code=404, detail="Care request not found")
    if referral.status not in {
        "pending_operator_review",
        "contacted_provider",
        "provider_assigned",
    }:
        raise HTTPException(
            status_code=409,
            detail="This request can no longer be withdrawn before provider handoff",
        )

    prior_status = referral.status
    referral.status = "cancelled"
    referral.updated_at = datetime.now(UTC)
    db.add(
        ReferralEventRecordORM(
            referral_id=referral.id,
            event="family_withdrew",
            from_status=prior_status,
            to_status=referral.status,
            actor_type="family",
            actor_id=family.subject,
            notes="Family withdrew the request before provider referral was sent.",
            metadata_json={},
        )
    )
    db.flush()
    return _request_item(db, referral)


@router.post("/submit-to-provider", response_model=UserProviderRequestResponse)
def submit_user_provider_request(
    payload: UserProviderRequestRequest,
    db: DbSession,
    settings: SettingsDep,
    family: Annotated[AuthPrincipal, Depends(require_permission(READ_OWN_CARE_REQUESTS))],
) -> UserProviderRequestResponse:
    """Submit a care request directly to a selected provider.

    This is used when a user selects a provider from AI recommendations
    and wants to submit a service request. The request goes directly to
    the provider's dashboard with status pending_provider_response.
    """
    if not settings.is_real_deployment:
        raise HTTPException(
            status_code=409,
            detail="Real provider referrals are unavailable in demo and development modes",
        )

    # Verify the user has a pending referral for this provider
    referral = (
        db.query(ReferralRecordORM)
        .filter_by(
            family_auth0_subject=family.subject,
            provider_id=payload.provider_id,
            status="pending_operator_review",
        )
        .one_or_none()
    )

    if referral is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "No pending referral found for this provider. "
                "Complete the referral workflow first."
            ),
        )

    if referral.share_consent_at is None or referral.contact_verified_at is None:
        raise HTTPException(
            status_code=400,
            detail="Stored provider-sharing consent and phone verification are required",
        )

    # Verify consent and contact verification
    if not payload.share_consent:
        raise HTTPException(
            status_code=400,
            detail="Consent to share care summary and contact details is required",
        )

    if not payload.contact_verified:
        raise HTTPException(
            status_code=400,
            detail="Phone number must be verified before submitting provider request",
        )

    # Check if provider exists and is active
    provider = db.get(ProviderRecordORM, referral.provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    if not provider.is_active or provider.verification_status != "verified":
        raise HTTPException(
            status_code=400,
            detail="Provider is no longer active and verified",
        )

    now = datetime.now(UTC)

    # Update the referral status and persist consent
    prior_status = referral.status
    referral.status = "pending_provider_response"
    referral.share_consent_at = now
    referral.contact_verified_at = now if payload.contact_verified else referral.contact_verified_at
    db.add(
        ReferralEventRecordORM(
            referral_id=referral.id,
            event="family_consented_to_provider",
            from_status=prior_status,
            to_status=referral.status,
            actor_type="family",
            actor_id=family.subject,
            notes=(
                "Family consented to share care summary and contact details with "
                "selected provider."
            ),
            metadata_json={
                "share_consent": payload.share_consent,
                "contact_verified": payload.contact_verified,
            },
        )
    )
    db.flush()

    # Send notification to provider about new request
    try:
        session = db.get(SessionRecord, referral.session_id)
        intake = IntakeRecord.model_validate(
            session.intake.structured_json if session.intake else {}
        )
        care_summary = (
            f"Age: {intake.care_recipient.age or 'Not provided'}, "
            f"Care types: {', '.join(intake.care_needs.requested_care_types) or 'Not specified'}, "
            f"Location: {intake.preferred_postal_code() or 'Not provided'}, "
            f"Budget: ₹{intake.financial.monthly_budget_max or 'Not specified'}/month"
        )
        family_name = intake.caller.name

        provider_application = (
            db.query(ProviderApplicationRecordORM)
            .filter_by(provider_id=provider.id, status="approved")
            .first()
        )
        if provider_application is not None:
            create_in_app_notification(
                db,
                recipient_subject=provider_application.auth0_subject,
                notification_type="new_provider_referral",
                title="New patient care request",
                body=(
                    "A family submitted a consented, contact-verified request to "
                    "your organization."
                ),
                resource_id=referral.id,
            )
        if provider.contact_json and provider.contact_json.get("email"):
            notify_provider_of_new_request(
                db,
                settings=settings,
                provider_email=provider.contact_json["email"],
                provider_name=provider.name,
                referral_id=referral.id,
                family_name=family_name,
                care_summary=care_summary,
            )
    except NotificationDeliveryError as exc:
        logger.warning("Failed to queue provider notification", extra={"error": str(exc)})

    # Return the request item
    provider_name = provider.name if provider else None
    return UserProviderRequestResponse(
        reference_id=referral.id,
        provider_id=referral.provider_id,
        provider_name=provider_name,
        status=referral.status,
        submitted_at=referral.created_at.isoformat(),
        contact_verified=referral.contact_verified_at is not None,
    )
