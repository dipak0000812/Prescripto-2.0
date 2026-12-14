from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from alembic import command
from app.config import clear_settings_cache, get_settings
from app.db.database import Base
from app.db.tables import (
    InAppNotificationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    RequestComplaintRecordORM,
    RequestEventRecordORM,
    SessionRecord,
)
from app.services.tracking import generate_unique_request_code, record_request_event


@pytest.fixture()
def memory_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with factory() as session:
        yield session
        session.rollback()


def test_request_code_generator_is_unique_monotonic_and_never_reused(memory_db) -> None:
    first = generate_unique_request_code(memory_db, year=2026)
    second = generate_unique_request_code(memory_db, year=2026)
    third = generate_unique_request_code(memory_db, year=2026)
    assert first == "ZK-2026-000001"
    assert second == "ZK-2026-000002"
    assert third == "ZK-2026-000003"

    sess = SessionRecord(id="sess-req-code-1")
    memory_db.add(sess)
    memory_db.flush()
    ref = ReferralRecordORM(
        id="ref-req-code-1",
        session_id=sess.id,
        provider_id="prov-1",
        tracking_code="ZNK-AAAA1111",
        request_code=second,
        status="submitted",
    )
    memory_db.add(ref)
    memory_db.commit()

    # Delete the row holding ZK-2026-000002; sequence must still never reuse it.
    memory_db.delete(ref)
    memory_db.commit()

    fourth = generate_unique_request_code(memory_db, year=2026)
    other_year = generate_unique_request_code(memory_db, year=2027)
    assert fourth == "ZK-2026-000004"
    assert other_year == "ZK-2027-000001"


def test_provider_capacity_bio_and_service_areas_have_safe_defaults(memory_db) -> None:
    default_provider = ProviderRecordORM(
        id="prov-default-cap",
        name="Care Default",
        provider_type="home_care",
        payload_json={},
    )
    custom_provider = ProviderRecordORM(
        id="prov-custom-cap",
        name="Care Multi",
        provider_type="home_care",
        payload_json={},
        capacity=3,
        bio="Verified elder nursing agency.",
        service_areas_json=["Pune", "Pimpri-Chinchwad"],
    )
    memory_db.add_all([default_provider, custom_provider])
    memory_db.commit()

    loaded_default = memory_db.get(ProviderRecordORM, "prov-default-cap")
    loaded_custom = memory_db.get(ProviderRecordORM, "prov-custom-cap")
    assert loaded_default is not None
    assert loaded_default.capacity == 1
    assert loaded_default.bio is None
    assert loaded_default.service_areas_json is None
    assert loaded_custom is not None
    assert loaded_custom.capacity == 3
    assert loaded_custom.bio == "Verified elder nursing agency."
    assert loaded_custom.service_areas_json == ["Pune", "Pimpri-Chinchwad"]


def test_request_events_complaints_waitlist_and_notification_role(memory_db) -> None:
    sess = SessionRecord(id="sess-mvp-1")
    memory_db.add(sess)
    memory_db.flush()

    req_code = generate_unique_request_code(memory_db, year=2026)
    referral = ReferralRecordORM(
        id="ref-mvp-1",
        session_id=sess.id,
        provider_id="prov-1",
        family_auth0_subject="local|patient-1",
        tracking_code="ZNK-MVP11111",
        request_code=req_code,
        care_start_date=date(2026, 12, 20),
        care_end_date=date(2026, 12, 30),
        care_summary="Post-stroke daytime physiotherapy and medication help.",
        patient_name="Asha Kulkarni",
        patient_phone="+919822001122",
        patient_email="asha@example.in",
        status="submitted",
    )
    memory_db.add(referral)
    memory_db.flush()

    event = record_request_event(
        memory_db,
        referral_id=referral.id,
        event="submitted",
        from_status=None,
        to_status="submitted",
        actor_type="patient",
        actor_role="patient",
        actor_id="local|patient-1",
        notes="Initial request submitted by patient.",
    )
    complaint = RequestComplaintRecordORM(
        referral_id=referral.id,
        user_subject="local|patient-1",
        reason="No provider response after 72 hours.",
    )
    memory_db.add(complaint)
    notif = InAppNotificationRecordORM(
        recipient_subject="local|patient-1",
        recipient_role="patient",
        notification_type="request_submitted",
        title="Request received",
        body=f"Your request {req_code} is awaiting admin review.",
        resource_id=referral.id,
    )
    memory_db.add(notif)
    memory_db.commit()

    assert isinstance(event, RequestEventRecordORM)
    assert event.actor_role == "patient"
    assert complaint.status == "open"
    assert notif.recipient_role == "patient"


def test_waitlist_record_persists_dates_and_status(memory_db) -> None:
    from app.db.tables import ProviderWaitlistRecordORM

    entry = ProviderWaitlistRecordORM(
        provider_id="prov-wait-1",
        user_subject="local|patient-2",
        care_start_date=date(2026, 12, 21),
        care_end_date=date(2026, 12, 25),
    )
    memory_db.add(entry)
    memory_db.commit()

    loaded = memory_db.get(ProviderWaitlistRecordORM, entry.id)
    assert loaded is not None
    assert loaded.status == "waiting"
    assert loaded.care_start_date == date(2026, 12, 21)
    assert loaded.care_end_date == date(2026, 12, 25)


def test_mvp_config_flags_and_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENABLE_AVAILABILITY_CHECKS", raising=False)
    monkeypatch.delenv("COMPLAINT_AFTER_HOURS", raising=False)
    clear_settings_cache()
    defaults = get_settings()
    assert defaults.enable_availability_checks is True
    assert defaults.complaint_after_hours == 72

    monkeypatch.setenv("ENABLE_AVAILABILITY_CHECKS", "false")
    monkeypatch.setenv("COMPLAINT_AFTER_HOURS", "48")
    clear_settings_cache()
    updated = get_settings()
    assert updated.enable_availability_checks is False
    assert updated.complaint_after_hours == 48
    clear_settings_cache()


def test_phase1_alembic_upgrade_downgrade_upgrade_preserves_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "phase1_migration.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    clear_settings_cache()

    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    # Upgrade to the prior head first, seed legacy rows, then upgrade/downgrade/upgrade.
    command.upgrade(cfg, "a1b2c3d4e5f6")

    engine = create_engine(db_url)
    now = datetime.now(UTC)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (auth0_subject, email, display_name, roles_json, is_active, "
                "created_at, updated_at) VALUES (:sub, :email, :name, :roles, 1, :ts, :ts)"
            ),
            {
                "sub": "local|legacy-patient",
                "email": "legacy@example.in",
                "name": "Legacy Patient",
                "roles": '["patient"]',
                "ts": now,
            },
        )
        conn.execute(
            text(
                "INSERT INTO providers (id, name, provider_type, payload_json, "
                "verification_status, is_active, created_at) VALUES (:id, :name, :ptype, "
                ":payload, 'verified', 1, :ts)"
            ),
            {
                "id": "prov-legacy-1",
                "name": "Legacy Home Care",
                "ptype": "home_care",
                "payload": "{}",
                "ts": now,
            },
        )
        conn.execute(
            text(
                "INSERT INTO sessions (id, phone_verification_sent_count, "
                "phone_verification_attempt_count, status, current_state, created_at, updated_at) "
                "VALUES (:id, 0, 0, 'active', 'GREETING', :ts, :ts)"
            ),
            {"id": "sess-legacy-1", "ts": now},
        )
        conn.execute(
            text(
                "INSERT INTO referrals (id, session_id, provider_id, family_auth0_subject, "
                "tracking_code, status, validation_snapshot, created_at, updated_at) "
                "VALUES (:id, :sid, :pid, :fsub, :tcode, 'pending_operator_review', '{}', :ts, :ts)"
            ),
            {
                "id": "ref-legacy-1",
                "sid": "sess-legacy-1",
                "pid": "prov-legacy-1",
                "fsub": "local|legacy-patient",
                "tcode": "ZNK-LEGACY01",
                "ts": now,
            },
        )
        conn.execute(
            text(
                "INSERT INTO referral_events (id, referral_id, event, from_status, to_status, "
                "actor_type, actor_id, notes, metadata_json, created_at) "
                "VALUES (:id, :rid, 'family_submitted', 'awaiting_confirmation', "
                "'pending_operator_review', 'family', :aid, 'submitted', '{}', :ts)"
            ),
            {"id": "ev-legacy-1", "rid": "ref-legacy-1", "aid": "sess-legacy-1", "ts": now},
        )

    command.upgrade(cfg, "head")

    inspector = inspect(create_engine(db_url))
    tables = set(inspector.get_table_names())
    assert {"request_code_sequences", "complaints", "waitlists"} <= tables

    with engine.connect() as conn:
        prov_cap = conn.execute(
            text("SELECT capacity FROM providers WHERE id = 'prov-legacy-1'")
        ).scalar_one()
        ref_row = conn.execute(
            text("SELECT tracking_code, request_code FROM referrals WHERE id = 'ref-legacy-1'")
        ).one()
        ev_role = conn.execute(
            text("SELECT actor_role FROM referral_events WHERE id = 'ev-legacy-1'")
        ).scalar_one()
        assert prov_cap == 1
        assert ref_row[0] == "ZNK-LEGACY01"
        assert ref_row[1] and ref_row[1].startswith("ZK-")
        assert ev_role == "patient"

    command.downgrade(cfg, "-1")
    with engine.connect() as conn:
        surviving_tracking = conn.execute(
            text("SELECT tracking_code FROM referrals WHERE id = 'ref-legacy-1'")
        ).scalar_one()
        assert surviving_tracking == "ZNK-LEGACY01"

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        reupgraded_code = conn.execute(
            text("SELECT request_code FROM referrals WHERE id = 'ref-legacy-1'")
        ).scalar_one()
        assert reupgraded_code and reupgraded_code.startswith("ZK-")
