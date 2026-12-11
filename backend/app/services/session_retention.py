from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.tables import (
    CallRecord,
    CareRecommendationRecordORM,
    FamilyProfileResumeTokenRecordORM,
    FamilyProfileVerificationRecordORM,
    IntakeRecordORM,
    MatchRecordORM,
    MessageRecord,
    NotificationOutboxRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    SavedFamilyProfileRecordORM,
    SessionRecord,
)

OPEN_REFERRAL_STATUSES = (
    "pending_operator_review",
    "contacted_provider",
    "submitted_to_provider",
    "provider_accepted",
)


def delete_expired_sessions(session: Session, *, retention_days: int) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    open_referral_session_ids = select(ReferralRecordORM.session_id).where(
        ReferralRecordORM.status.in_(OPEN_REFERRAL_STATUSES)
    )
    expired_ids = [
        row.id
        for row in session.query(SessionRecord.id)
        .filter(
            SessionRecord.created_at < cutoff,
            ~SessionRecord.id.in_(open_referral_session_ids),
        )
        .all()
    ]
    if not expired_ids:
        return 0

    referral_ids = [
        row.id
        for row in session.query(ReferralRecordORM.id)
        .filter(ReferralRecordORM.session_id.in_(expired_ids))
        .all()
    ]
    if referral_ids:
        session.query(ReferralEventRecordORM).filter(
            ReferralEventRecordORM.referral_id.in_(referral_ids)
        ).delete(synchronize_session=False)
    session.query(ReferralRecordORM).filter(
        ReferralRecordORM.session_id.in_(expired_ids)
    ).delete(synchronize_session=False)
    session.query(CallRecord).filter(CallRecord.session_id.in_(expired_ids)).delete(
        synchronize_session=False
    )
    session.query(CareRecommendationRecordORM).filter(
        CareRecommendationRecordORM.session_id.in_(expired_ids)
    ).delete(synchronize_session=False)
    session.query(MatchRecordORM).filter(MatchRecordORM.session_id.in_(expired_ids)).delete(
        synchronize_session=False
    )
    session.query(MessageRecord).filter(MessageRecord.session_id.in_(expired_ids)).delete(
        synchronize_session=False
    )
    session.query(IntakeRecordORM).filter(IntakeRecordORM.session_id.in_(expired_ids)).delete(
        synchronize_session=False
    )
    session.query(SessionRecord).filter(SessionRecord.id.in_(expired_ids)).delete(
        synchronize_session=False
    )
    session.flush()
    session.expire_all()
    return len(expired_ids)


def delete_expired_family_profiles(session: Session) -> int:
    now = datetime.now(UTC)
    expired_count = (
        session.query(SavedFamilyProfileRecordORM)
        .filter(SavedFamilyProfileRecordORM.expires_at <= now)
        .delete(synchronize_session=False)
    )
    session.query(FamilyProfileResumeTokenRecordORM).filter(
        FamilyProfileResumeTokenRecordORM.expires_at <= now
    ).delete(synchronize_session=False)
    verification_cutoff = now - timedelta(days=1)
    session.query(FamilyProfileVerificationRecordORM).filter(
        FamilyProfileVerificationRecordORM.last_sent_at < verification_cutoff
    ).delete(synchronize_session=False)
    notification_cutoff = now - timedelta(days=30)
    session.query(NotificationOutboxRecordORM).filter(
        NotificationOutboxRecordORM.status.in_(("sent", "failed")),
        NotificationOutboxRecordORM.created_at < notification_cutoff,
    ).delete(synchronize_session=False)
    session.flush()
    session.expire_all()
    return expired_count
