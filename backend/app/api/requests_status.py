from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import get_db_session
from app.db.tables import ProviderRecordORM, ReferralEventRecordORM, ReferralRecordORM
from app.services.rate_limit import client_ip_from_request, request_status_rate_limiter

router = APIRouter(prefix="/requests", tags=["request tracking"])
DbSession = Annotated[Session, Depends(get_db_session)]

_PUBLIC_STATUS_MAP = {
    "provider_accepted": "accepted",
    "accepted": "accepted",
    "provider_declined": "rejected",
    "rejected": "rejected",
    "cancelled": "withdrawn",
    "withdrawn": "withdrawn",
}


class RequestTimelineEntry(BaseModel):
    status: str
    timestamp: str


class RequestTrackingResponse(BaseModel):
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
    """Look up non-PII status and timeline for a single referral tracking code."""
    request_status_rate_limiter.check(client_ip_from_request(request))
    normalized = code.strip().upper()
    referral = db.query(ReferralRecordORM).filter_by(tracking_code=normalized).one_or_none()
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
            status=_public_status(event.to_status),
            timestamp=event.created_at.isoformat(),
        )
        for event in events
    ]
    if not timeline:
        timeline = [
            RequestTimelineEntry(
                status=_public_status(referral.status),
                timestamp=referral.updated_at.isoformat(),
            )
        ]

    return RequestTrackingResponse(
        tracking_code=normalized,
        status=_public_status(referral.status),
        raw_status=referral.status,
        provider_name=provider.name if provider is not None else None,
        submitted_at=referral.created_at.isoformat(),
        updated_at=referral.updated_at.isoformat(),
        responded_at=referral.responded_at.isoformat() if referral.responded_at else None,
        timeline=timeline,
    )
