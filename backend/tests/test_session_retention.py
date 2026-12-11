from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.tables import (
    FamilyProfileResumeTokenRecordORM,
    FamilyProfileVerificationRecordORM,
    IntakeRecordORM,
    MessageRecord,
    ReferralRecordORM,
    SavedFamilyProfileRecordORM,
    SessionRecord,
)
from app.services.session_retention import (
    delete_expired_family_profiles,
    delete_expired_sessions,
)


def test_retention_deletes_expired_sessions_but_preserves_open_referrals() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    now = datetime.now(UTC)
    with Session(engine) as db:
        expired = SessionRecord(id="expired-session", created_at=now - timedelta(days=10))
        current = SessionRecord(id="current-session", created_at=now)
        open_referral = SessionRecord(
            id="open-referral-session",
            created_at=now - timedelta(days=10),
        )
        db.add_all([expired, current, open_referral])
        db.flush()
        db.add_all(
            [
                IntakeRecordORM(session_id=expired.id, structured_json={}),
                IntakeRecordORM(session_id=open_referral.id, structured_json={}),
                MessageRecord(session_id=expired.id, role="user", content="Expired"),
                ReferralRecordORM(
                    session_id=open_referral.id,
                    provider_id="verified-provider",
                    status="pending_operator_review",
                    validation_snapshot={},
                ),
            ]
        )
        db.commit()

        expired_id = expired.id
        current_id = current.id
        open_referral_id = open_referral.id
        deleted_count = delete_expired_sessions(db, retention_days=7)

        assert deleted_count == 1
        assert db.get(SessionRecord, expired_id) is None
        assert db.get(SessionRecord, current_id) is not None
        assert db.get(SessionRecord, open_referral_id) is not None
        assert db.query(MessageRecord).filter_by(session_id=expired_id).count() == 0
        assert db.query(ReferralRecordORM).filter_by(session_id=open_referral_id).count() == 1


def test_family_profile_retention_removes_expired_profiles_and_resume_tokens() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.add_all(
            [
                SavedFamilyProfileRecordORM(
                    id="expired-profile",
                    phone_lookup_hash="expired-hash",
                    encrypted_profile="encrypted",
                    created_at=now - timedelta(days=91),
                    updated_at=now - timedelta(days=91),
                    expires_at=now - timedelta(days=1),
                ),
                SavedFamilyProfileRecordORM(
                    id="active-profile",
                    phone_lookup_hash="active-hash",
                    encrypted_profile="encrypted",
                    created_at=now,
                    updated_at=now,
                    expires_at=now + timedelta(days=89),
                ),
                FamilyProfileResumeTokenRecordORM(
                    token_hash="expired-token",
                    phone_lookup_hash="active-hash",
                    expires_at=now - timedelta(seconds=1),
                    created_at=now - timedelta(minutes=6),
                ),
                FamilyProfileVerificationRecordORM(
                    phone_lookup_hash="stale-verification",
                    last_sent_at=now - timedelta(days=2),
                    sent_count=1,
                    attempt_count=1,
                ),
            ]
        )
        db.commit()

        deleted_count = delete_expired_family_profiles(db)

        assert deleted_count == 1
        assert db.get(SavedFamilyProfileRecordORM, "expired-profile") is None
        assert db.get(SavedFamilyProfileRecordORM, "active-profile") is not None
        assert db.get(FamilyProfileResumeTokenRecordORM, "expired-token") is None
        assert db.get(FamilyProfileVerificationRecordORM, "stale-verification") is None
