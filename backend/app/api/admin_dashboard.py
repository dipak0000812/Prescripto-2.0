from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.database import get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ReferralRecordORM,
    UserRecordORM,
)
from app.security.auth0 import VIEW_ADMIN_DASHBOARD, require_permission

router = APIRouter(
    prefix="/admin",
    tags=["admin dashboard"],
    dependencies=[Depends(require_permission(VIEW_ADMIN_DASHBOARD))],
)
DbSession = Annotated[Session, Depends(get_db_session)]


class DailyCount(BaseModel):
    day: str
    count: int


class AdminDashboardResponse(BaseModel):
    total_users: int
    patients: int
    providers: int
    applications: dict[str, int]
    referrals: dict[str, int]
    acceptance_rate: float
    signups_by_day: list[DailyCount]
    referrals_by_day: list[DailyCount]


class AdminUserItem(BaseModel):
    subject: str
    email: str | None
    name: str | None
    role: str
    created_at: str


def _day_counts(rows: list[tuple[datetime]], first_day: date, days: int) -> list[DailyCount]:
    totals: dict[date, int] = {}
    for (created_at,) in rows:
        day = created_at.date()
        totals[day] = totals.get(day, 0) + 1
    return [
        DailyCount(
            day=(first_day + timedelta(days=index)).isoformat(),
            count=totals.get(first_day + timedelta(days=index), 0),
        )
        for index in range(days)
    ]


@router.get("/dashboard", response_model=AdminDashboardResponse)
def get_admin_dashboard(
    db: DbSession,
    days: Literal[7, 30, 90] = Query(default=30),
) -> AdminDashboardResponse:
    now = datetime.now(UTC)
    first_day = now.date() - timedelta(days=days - 1)
    users = db.query(UserRecordORM).all()
    patient_count = sum("patient" in (user.roles_json or []) for user in users)
    provider_subjects = {
        subject
        for (subject,) in db.query(ProviderApplicationRecordORM.auth0_subject)
        .filter_by(status="approved")
        .distinct()
        .all()
    }

    application_counts = {
        status: count
        for status, count in db.query(
            ProviderApplicationRecordORM.status,
            func.count(ProviderApplicationRecordORM.id),
        )
        .group_by(ProviderApplicationRecordORM.status)
        .all()
    }
    referral_counts = {
        status: count
        for status, count in db.query(
            ReferralRecordORM.status,
            func.count(ReferralRecordORM.id),
        )
        .group_by(ReferralRecordORM.status)
        .all()
    }
    accepted = referral_counts.get("provider_accepted", 0)
    answered = accepted + referral_counts.get("provider_declined", 0)
    signup_rows = (
        db.query(UserRecordORM.created_at)
        .filter(func.date(UserRecordORM.created_at) >= first_day)
        .all()
    )
    referral_rows = (
        db.query(ReferralRecordORM.created_at)
        .filter(func.date(ReferralRecordORM.created_at) >= first_day)
        .all()
    )

    return AdminDashboardResponse(
        total_users=len(users),
        patients=patient_count,
        providers=len(provider_subjects),
        applications={
            status: application_counts.get(status, 0)
            for status in ("pending_review", "approved", "rejected")
        },
        referrals=referral_counts,
        acceptance_rate=round((accepted / answered) * 100, 1) if answered else 0.0,
        signups_by_day=_day_counts(signup_rows, first_day, days),
        referrals_by_day=_day_counts(referral_rows, first_day, days),
    )


@router.get("/users", response_model=list[AdminUserItem])
def list_admin_users(
    db: DbSession,
    role: Literal["patient", "provider", "provider_applicant"] = Query(...),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AdminUserItem]:
    if role == "provider":
        subjects = {
            subject
            for (subject,) in db.query(ProviderApplicationRecordORM.auth0_subject)
            .filter_by(status="approved")
            .distinct()
            .all()
        }
    else:
        subjects: set[str] = set()
        for subject, roles in db.query(
            UserRecordORM.auth0_subject,
            UserRecordORM.roles_json,
        ).all():
            if role in (roles or []):
                subjects.add(subject)

    users = (
        db.query(UserRecordORM)
        .filter(UserRecordORM.auth0_subject.in_(subjects))
        .order_by(UserRecordORM.created_at.desc())
        .limit(limit)
        .all()
    )
    applications_by_subject = {}
    if role == "provider":
        applications = (
            db.query(ProviderApplicationRecordORM)
            .filter(
                ProviderApplicationRecordORM.status == "approved",
                ProviderApplicationRecordORM.auth0_subject.in_(subjects),
            )
            .all()
        )
        applications_by_subject = {
            application.auth0_subject: application
            for application in applications
        }
    results = []
    for user in users:
        application = applications_by_subject.get(user.auth0_subject)
        results.append(
            AdminUserItem(
                subject=user.auth0_subject,
                email=user.email,
                name=user.display_name or (application.contact_name if application else None),
                role=role,
                created_at=user.created_at.isoformat(),
            )
        )
    return results
