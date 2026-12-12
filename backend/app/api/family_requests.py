from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import get_db_session
from app.db.tables import ProviderRecordORM, ReferralEventRecordORM, ReferralRecordORM
from app.security.auth0 import (
    READ_OWN_CARE_REQUESTS,
    WITHDRAW_OWN_CARE_REQUESTS,
    AuthPrincipal,
    require_permission,
)

router = APIRouter(prefix="/family/requests", tags=["family care requests"])
DbSession = Annotated[Session, Depends(get_db_session)]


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
