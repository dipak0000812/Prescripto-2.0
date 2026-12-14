from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.pagination import paginated_payload
from app.db.database import get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    RequestComplaintRecordORM,
    UserRecordORM,
)
from app.security.auth0 import VIEW_ADMIN_DASHBOARD, require_permission

router = APIRouter(
    prefix="/admin",
    tags=["admin dashboard"],
    dependencies=[Depends(require_permission(VIEW_ADMIN_DASHBOARD))],
)
DbSession = Annotated[Session, Depends(get_db_session)]

_ACCEPTED_STATUSES = frozenset({"provider_accepted", "accepted", "accepted_by_provider"})
_REJECTED_STATUSES = frozenset({"provider_declined", "rejected", "rejected_by_provider"})


class DailyCount(BaseModel):
    day: str
    count: int


class AdminDashboardResponse(BaseModel):
    total_users: int
    patients: int
    providers: int
    provider_counts: dict[str, int]
    applications: dict[str, int]
    referrals: dict[str, int]
    new_providers_7d: int
    new_providers_30d: int
    new_referrals_7d: int
    new_referrals_30d: int
    acceptance_rate: float
    open_complaints: int = 0
    overdue_requests: int = 0
    signups_by_day: list[DailyCount]
    referrals_by_day: list[DailyCount]


class AdminAnalyticsResponse(BaseModel):
    days: int
    from_date: str
    to_date: str
    provider_signups: list[DailyCount]
    applications_submitted: list[DailyCount]
    referrals_created: list[DailyCount]
    referrals_accepted: list[DailyCount]
    referrals_rejected: list[DailyCount]
    complaints_created: list[DailyCount] = []


class AdminUserItem(BaseModel):
    subject: str
    email: str | None
    name: str | None
    role: str
    roles: list[str]
    is_active: bool
    created_at: str


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _day_counts(
    timestamps: list[datetime],
    first_day: date,
    total_days: int,
) -> list[DailyCount]:
    totals: dict[date, int] = {}
    for ts in timestamps:
        day = _ensure_utc(ts).date()
        totals[day] = totals.get(day, 0) + 1
    return [
        DailyCount(
            day=(first_day + timedelta(days=index)).isoformat(),
            count=totals.get(first_day + timedelta(days=index), 0),
        )
        for index in range(total_days)
    ]


def _parse_analytics_window(
    *,
    days: int,
    from_raw: str | None,
    to_raw: str | None,
) -> tuple[date, date, int]:
    today = datetime.now(UTC).date()
    end_date = today
    if to_raw and to_raw.strip():
        try:
            end_date = date.fromisoformat(to_raw.strip())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid 'to' date format") from exc

    start_date = end_date - timedelta(days=days - 1)
    if from_raw and from_raw.strip():
        try:
            start_date = date.fromisoformat(from_raw.strip())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid 'from' date format") from exc

    if start_date > end_date:
        raise HTTPException(status_code=422, detail="'from' date must be on or before 'to' date")
    span = (end_date - start_date).days + 1
    if span > 366:
        raise HTTPException(status_code=422, detail="Analytics range cannot exceed 366 days")
    return start_date, end_date, span


@router.get("/dashboard", response_model=AdminDashboardResponse)
def get_admin_dashboard(
    db: DbSession,
    days: int = Query(default=30),
) -> AdminDashboardResponse:
    if days not in {7, 30, 90}:
        raise HTTPException(status_code=422, detail="days must be 7, 30, or 90")
    now = datetime.now(UTC)
    first_day = now.date() - timedelta(days=days - 1)
    cutoff_7d = now - timedelta(days=7)
    cutoff_30d = now - timedelta(days=30)

    users = db.query(UserRecordORM).all()
    patient_count = sum("patient" in (user.roles_json or []) for user in users)

    provider_rows = db.query(ProviderRecordORM).all()
    verified_count = sum(1 for row in provider_rows if row.verification_status == "verified")
    demo_count = sum(1 for row in provider_rows if row.verification_status == "demo")
    active_verified = sum(
        1 for row in provider_rows if row.verification_status == "verified" and row.is_active
    )
    inactive_verified = verified_count - active_verified

    approved_applications = (
        db.query(ProviderApplicationRecordORM).filter_by(status="approved").all()
    )
    provider_subjects = {app.auth0_subject for app in approved_applications}
    new_providers_7d = sum(
        1
        for app in approved_applications
        if app.reviewed_at is not None and _ensure_utc(app.reviewed_at) >= cutoff_7d
    )
    new_providers_30d = sum(
        1
        for app in approved_applications
        if app.reviewed_at is not None and _ensure_utc(app.reviewed_at) >= cutoff_30d
    )

    application_counts = {
        status: count
        for status, count in db.query(
            ProviderApplicationRecordORM.status,
            func.count(ProviderApplicationRecordORM.id),
        )
        .group_by(ProviderApplicationRecordORM.status)
        .all()
    }
    referrals = (
        db.query(ReferralRecordORM)
        .filter(ReferralRecordORM.status != "awaiting_confirmation")
        .all()
    )
    referral_counts: dict[str, int] = {}
    for row in referrals:
        referral_counts[row.status] = referral_counts.get(row.status, 0) + 1

    accepted = sum(referral_counts.get(s, 0) for s in _ACCEPTED_STATUSES)
    rejected = sum(referral_counts.get(s, 0) for s in _REJECTED_STATUSES)
    answered = accepted + rejected

    new_referrals_7d = sum(1 for row in referrals if _ensure_utc(row.created_at) >= cutoff_7d)
    new_referrals_30d = sum(1 for row in referrals if _ensure_utc(row.created_at) >= cutoff_30d)

    signup_timestamps = [
        row.created_at for row in users if _ensure_utc(row.created_at).date() >= first_day
    ]
    referral_timestamps = [
        row.created_at for row in referrals if _ensure_utc(row.created_at).date() >= first_day
    ]
    open_complaints = db.query(RequestComplaintRecordORM).filter_by(status="open").count()
    overdue_requests = sum(1 for row in referrals if row.flagged_overdue_at is not None)

    return AdminDashboardResponse(
        total_users=len(users),
        patients=patient_count,
        providers=len(provider_subjects),
        provider_counts={
            "verified": verified_count,
            "active": active_verified,
            "inactive": inactive_verified,
            "demo": demo_count,
            "total": len(provider_rows),
        },
        applications={
            status: application_counts.get(status, 0)
            for status in ("pending_review", "approved", "rejected")
        },
        referrals=referral_counts,
        new_providers_7d=new_providers_7d,
        new_providers_30d=new_providers_30d,
        new_referrals_7d=new_referrals_7d,
        new_referrals_30d=new_referrals_30d,
        acceptance_rate=round((accepted / answered) * 100, 1) if answered else 0.0,
        open_complaints=open_complaints,
        overdue_requests=overdue_requests,
        signups_by_day=_day_counts(signup_timestamps, first_day, days),
        referrals_by_day=_day_counts(referral_timestamps, first_day, days),
    )


@router.get("/analytics", response_model=AdminAnalyticsResponse)
def get_admin_analytics(
    db: DbSession,
    days: int = Query(default=30, ge=1, le=366),
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
) -> AdminAnalyticsResponse:
    """Return zero-filled daily time series for provider onboarding and referral activity."""
    start_date, end_date, span = _parse_analytics_window(
        days=days, from_raw=from_date, to_raw=to_date
    )

    def _in_window(ts: datetime | None) -> bool:
        if ts is None:
            return False
        d = _ensure_utc(ts).date()
        return start_date <= d <= end_date

    users = db.query(UserRecordORM).all()
    provider_signup_ts = [
        user.created_at
        for user in users
        if _in_window(user.created_at)
        and (
            "provider_applicant" in (user.roles_json or []) or "provider" in (user.roles_json or [])
        )
    ]

    applications = db.query(ProviderApplicationRecordORM).all()
    application_ts = [app.created_at for app in applications if _in_window(app.created_at)]

    referrals = (
        db.query(ReferralRecordORM)
        .filter(ReferralRecordORM.status != "awaiting_confirmation")
        .all()
    )
    referral_created_ts = [ref.created_at for ref in referrals if _in_window(ref.created_at)]
    referral_accepted_ts = [
        (ref.responded_at or ref.updated_at)
        for ref in referrals
        if ref.status in _ACCEPTED_STATUSES and _in_window(ref.responded_at or ref.updated_at)
    ]
    referral_rejected_ts = [
        (ref.responded_at or ref.updated_at)
        for ref in referrals
        if ref.status in _REJECTED_STATUSES and _in_window(ref.responded_at or ref.updated_at)
    ]
    complaints_ts = [
        c.created_at for c in db.query(RequestComplaintRecordORM).all() if _in_window(c.created_at)
    ]

    return AdminAnalyticsResponse(
        days=span,
        from_date=start_date.isoformat(),
        to_date=end_date.isoformat(),
        provider_signups=_day_counts(provider_signup_ts, start_date, span),
        applications_submitted=_day_counts(application_ts, start_date, span),
        referrals_created=_day_counts(referral_created_ts, start_date, span),
        referrals_accepted=_day_counts(referral_accepted_ts, start_date, span),
        referrals_rejected=_day_counts(referral_rejected_ts, start_date, span),
        complaints_created=_day_counts(complaints_ts, start_date, span),
    )


@router.get("/users")
def list_admin_users(
    db: DbSession,
    response: Response,
    role: str | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    limit: int = Query(default=100, ge=1, le=500),
):
    clean_role = (role or "").strip()
    allowed_roles = {"patient", "provider", "provider_applicant", "staff", "admin"}
    if clean_role and clean_role != "all" and clean_role not in allowed_roles:
        raise HTTPException(status_code=422, detail="Invalid role filter")

    approved_apps = db.query(ProviderApplicationRecordORM).filter_by(status="approved").all()
    approved_by_subject = {app.auth0_subject: app for app in approved_apps}
    all_users = db.query(UserRecordORM).order_by(UserRecordORM.created_at.desc()).all()

    items: list[AdminUserItem] = []
    for user in all_users:
        roles = list(user.roles_json or [])
        if user.auth0_subject in approved_by_subject and "provider" not in roles:
            roles.append("provider")
        if clean_role and clean_role != "all" and clean_role not in roles:
            continue
        application = approved_by_subject.get(user.auth0_subject)
        role_value = (
            clean_role if (clean_role and clean_role != "all") else (roles[0] if roles else "")
        )
        items.append(
            AdminUserItem(
                subject=user.auth0_subject,
                email=user.email,
                name=user.display_name or (application.contact_name if application else None),
                role=role_value,
                roles=roles,
                is_active=user.is_active,
                created_at=user.created_at.isoformat(),
            )
        )

    response.headers["X-Total-Count"] = str(len(items))
    if page is not None:
        return paginated_payload(items, page=page, page_size=page_size)
    return items[:limit]
