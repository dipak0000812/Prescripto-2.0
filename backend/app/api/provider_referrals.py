import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.schemas import ProviderReferralResponseRequest
from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    SessionRecord,
    UserRecordORM,
)
from app.models.intake import IntakeRecord
from app.security.auth0 import (
    READ_PROVIDER_REFERRALS,
    RESPOND_TO_PROVIDER_REFERRALS,
    AuthPrincipal,
    require_permission,
)
from app.services.audit import record_audit_event
from app.services.events import publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    notify_family_of_provider_response,
    notify_users_with_roles,
)

router = APIRouter(prefix="/provider/referrals", tags=["provider referrals"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

logger = logging.getLogger(__name__)


class ProviderReferralItem(BaseModel):
    referral_id: str
    tracking_code: str | None = None
    status: str
    submitted_at: str
    updated_at: str
    responded_at: str | None = None
    family: dict
    care_summary: dict
    response: str | None = None


def _owned_verified_provider_ids(db: Session, provider: AuthPrincipal) -> set[str]:
    applications = (
        db.query(ProviderApplicationRecordORM)
        .filter_by(auth0_subject=provider.subject, status="approved")
        .all()
    )
    provider_ids = {
        application.provider_id
        for application in applications
        if application.provider_id is not None
    }
    if not provider_ids:
        raise HTTPException(
            status_code=403,
            detail="An approved provider profile is required",
        )
    profiles = (
        db.query(ProviderRecordORM)
        .filter(
            ProviderRecordORM.id.in_(provider_ids),
            ProviderRecordORM.verification_status == "verified",
            ProviderRecordORM.is_active.is_(True),
        )
        .all()
    )
    verified_ids = {profile.id for profile in profiles}
    if not verified_ids:
        raise HTTPException(
            status_code=403,
            detail="No active, verified provider profile is linked to this account",
        )
    return verified_ids


def _provider_referral_item(
    db: Session,
    referral: ReferralRecordORM,
) -> ProviderReferralItem:
    session = db.get(SessionRecord, referral.session_id)
    if session is None or session.intake is None:
        raise HTTPException(status_code=409, detail="Referral details are no longer available")
    intake = IntakeRecord.model_validate(session.intake.structured_json)
    response_event = (
        db.query(ReferralEventRecordORM)
        .filter_by(referral_id=referral.id, event="provider_responded")
        .order_by(ReferralEventRecordORM.created_at.desc())
        .first()
    )
    return ProviderReferralItem(
        referral_id=referral.id,
        tracking_code=referral.tracking_code,
        status=referral.status,
        submitted_at=referral.created_at.isoformat(),
        updated_at=referral.updated_at.isoformat(),
        responded_at=referral.responded_at.isoformat() if referral.responded_at else None,
        family={
            "name": intake.caller.name,
            "phone": intake.caller.phone,
            "email": intake.caller.email,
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
        },
        response=response_event.notes if response_event is not None else None,
    )


def _get_owned_referral(
    db: Session,
    referral_id: str,
    provider_ids: set[str],
) -> ReferralRecordORM:
    referral = db.get(ReferralRecordORM, referral_id)
    if (
        referral is None
        or referral.provider_id not in provider_ids
        or referral.contact_verified_at is None
        or referral.share_consent_at is None
        or referral.status
        not in {
            "submitted_to_provider",
            "provider_accepted",
            "provider_declined",
            "completed",
            "pending_provider_response",
        }
    ):
        raise HTTPException(status_code=404, detail="Provider referral not found")
    return referral


@router.get("", response_model=list[ProviderReferralItem])
def list_provider_referrals(
    db: DbSession,
    provider: Annotated[
        AuthPrincipal,
        Depends(require_permission(READ_PROVIDER_REFERRALS)),
    ],
) -> list[ProviderReferralItem]:
    provider_ids = _owned_verified_provider_ids(db, provider)
    referrals = (
        db.query(ReferralRecordORM)
        .filter(
            ReferralRecordORM.provider_id.in_(provider_ids),
            ReferralRecordORM.contact_verified_at.is_not(None),
            ReferralRecordORM.share_consent_at.is_not(None),
            ReferralRecordORM.status.in_(
                [
                    "submitted_to_provider",
                    "provider_accepted",
                    "provider_declined",
                    "completed",
                    "pending_provider_response",
                ]
            ),
        )
        .order_by(ReferralRecordORM.created_at.desc())
        .all()
    )
    return [_provider_referral_item(db, referral) for referral in referrals]


@router.post("/{referral_id}/respond", response_model=ProviderReferralItem)
def respond_to_provider_referral(
    referral_id: str,
    payload: ProviderReferralResponseRequest,
    db: DbSession,
    settings: SettingsDep,
    provider: Annotated[
        AuthPrincipal,
        Depends(require_permission(RESPOND_TO_PROVIDER_REFERRALS)),
    ],
) -> ProviderReferralItem:
    provider_ids = _owned_verified_provider_ids(db, provider)
    referral = _get_owned_referral(db, referral_id, provider_ids)
    if referral.status not in {"submitted_to_provider", "pending_provider_response"}:
        raise HTTPException(
            status_code=409,
            detail="This referral has already received a provider response",
        )

    target_status, note_text = payload.resolved()
    now = datetime.now(UTC)
    prior_status = referral.status
    referral.status = target_status
    referral.responded_at = now
    referral.updated_at = now
    db.add(
        ReferralEventRecordORM(
            referral_id=referral.id,
            event="provider_responded",
            from_status=prior_status,
            to_status=target_status,
            actor_type="provider",
            actor_id=provider.subject,
            notes=note_text,
            metadata_json={},
        )
    )
    record_audit_event(
        db,
        actor_id=provider.subject,
        action="accept_referral" if target_status == "provider_accepted" else "reject_referral",
        target_type="referral",
        target_id=referral.id,
        notes=note_text,
        metadata={"provider_id": referral.provider_id, "tracking_code": referral.tracking_code},
    )
    db.flush()

    # Send notification to family and admins about provider response
    try:
        session = db.get(SessionRecord, referral.session_id)
        intake = IntakeRecord.model_validate(
            session.intake.structured_json if session and session.intake else {}
        )
        provider_record = db.get(ProviderRecordORM, referral.provider_id)
        if provider_record is None:
            raise HTTPException(status_code=409, detail="Provider profile is unavailable")

        response_text = "accepted" if target_status == "provider_accepted" else "declined"
        if referral.family_auth0_subject:
            create_in_app_notification(
                db,
                recipient_subject=referral.family_auth0_subject,
                notification_type="provider_response",
                title=f"Your care request was {response_text}",
                body=f"{provider_record.name} {response_text} your care request.",
                resource_id=referral.id,
            )
        notify_users_with_roles(
            db,
            roles={"admin", "staff"},
            notification_type="provider_referral_responded",
            title=f"Provider {response_text} referral",
            body=(
                f"{provider_record.name} {response_text} care request "
                f"{referral.tracking_code or referral.id}."
            ),
            resource_id=referral.id,
        )
        family_email = intake.caller.email
        if not family_email and referral.family_auth0_subject:
            family_user = (
                db.query(UserRecordORM)
                .filter_by(auth0_subject=referral.family_auth0_subject)
                .one_or_none()
            )
            family_email = family_user.email if family_user is not None else None
        if family_email:
            notify_family_of_provider_response(
                db,
                settings=settings,
                family_email=family_email,
                referral_id=referral.id,
                provider_name=provider_record.name,
                status=target_status,
                response=note_text,
            )
    except NotificationDeliveryError as exc:
        # Log but don't fail the request
        logger.warning("Failed to queue family notification", extra={"error": str(exc)})

    result = _provider_referral_item(db, referral)
    db.commit()
    publish_admin_event(
        "referral_responded",
        {
            "referral_id": referral.id,
            "tracking_code": referral.tracking_code,
            "provider_id": referral.provider_id,
            "status": target_status,
        },
    )
    return result


@router.get("/{referral_id}", response_model=ProviderReferralItem)
def read_provider_referral(
    referral_id: str,
    db: DbSession,
    provider: Annotated[
        AuthPrincipal,
        Depends(require_permission(READ_PROVIDER_REFERRALS)),
    ],
) -> ProviderReferralItem:
    provider_ids = _owned_verified_provider_ids(db, provider)
    referral = _get_owned_referral(db, referral_id, provider_ids)
    return _provider_referral_item(db, referral)
