from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db.database import get_db_session
from app.db.tables import ProviderRecordORM, ReferralEventRecordORM, ReferralRecordORM
from app.services.rate_limit import client_ip_from_request, request_status_rate_limiter

router = APIRouter(prefix="/requests", tags=["request tracking"])
DbSession = Annotated[Session, Depends(get_db_session)]

_PUBLIC_STATUS_MAP = {
    "provider_accepted": "accepted",
    "accepted_by_provider": "accepted",
    "accepted": "accepted",
    "provider_declined": "rejected",
    "rejected_by_provider": "rejected",
    "rejected_by_admin": "rejected",
    "rejected": "rejected",
    "cancelled": "withdrawn",
    "withdrawn": "withdrawn",
}


class RequestTimelineEntry(BaseModel):
    event: str | None = None
    status: str
    actor_role: str | None = None
    note: str | None = None
    timestamp: str


class RequestTrackingResponse(BaseModel):
    request_code: str | None = None
    tracking_code: str
    status: str
    raw_status: str
    provider_name: str | None
    submitted_at: str
    updated_at: str
    responded_at: str | None
    timeline: list[RequestTimelineEntry]


def _public_status(raw_status: str) -> str:
    return _PUBLIC_STATUS_MAP.get(raw_status, raw_status)


@router.get("/status", response_model=RequestTrackingResponse)
def get_request_status(
    request: Request,
    db: DbSession,
    code: str = Query(min_length=4, max_length=32),
) -> RequestTrackingResponse:
    """Look up non-PII status and timeline for a permanent ZK request ID or tracking code."""
    request_status_rate_limiter.check(client_ip_from_request(request))
    normalized = code.strip().upper()
    referral = (
        db.query(ReferralRecordORM)
        .filter(
            or_(
                ReferralRecordORM.request_code == normalized,
                ReferralRecordORM.tracking_code == normalized,
            )
        )
        .one_or_none()
    )
    if referral is None or referral.status == "awaiting_confirmation":
        raise HTTPException(status_code=404, detail="Care request tracking code not found")

    provider = db.get(ProviderRecordORM, referral.provider_id)
    events = (
        db.query(ReferralEventRecordORM)
        .filter_by(referral_id=referral.id)
        .order_by(ReferralEventRecordORM.created_at.asc())
        .all()
    )
    timeline = [
        RequestTimelineEntry(
            event=event.event,
            status=_public_status(event.to_status),
            actor_role=event.actor_role or event.actor_type,
            note=(
                None
                if (event.actor_role or event.actor_type) in {"patient", "family"}
                else event.notes
            ),
            timestamp=event.created_at.isoformat(),
        )
        for event in events
    ]
    if not timeline:
        timeline = [
            RequestTimelineEntry(
                event=referral.status,
                status=_public_status(referral.status),
                timestamp=referral.updated_at.isoformat(),
            )
        ]

    return RequestTrackingResponse(
        request_code=referral.request_code,
        tracking_code=referral.tracking_code or normalized,
        status=_public_status(referral.status),
        raw_status=referral.status,
        provider_name=provider.name if provider is not None else None,
        submitted_at=referral.created_at.isoformat(),
        updated_at=referral.updated_at.isoformat(),
        responded_at=referral.responded_at.isoformat() if referral.responded_at else None,
        timeline=timeline,
    )
