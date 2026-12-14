import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import (
    InAppNotificationRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    UserRecordORM,
)
from app.main import app
from app.security.auth import hash_password


def _seed_phase5_data(session_factory) -> None:
    with session_factory() as db:
        db.add_all(
            [
                UserRecordORM(
                    auth0_subject="local|admin-p5",
                    email="admin.p5@zenkai.care",
                    display_name="Admin P5",
                    roles_json=["admin"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov1-p5",
                    email="prov1.p5@zenkai.care",
                    display_name="Provider One P5",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov2-p5",
                    email="prov2.p5@zenkai.care",
                    display_name="Provider Two P5",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
            ]
        )
        for pid, sub, name, lic in (
            ("prov-p5-1", "local|prov1-p5", "Slot One Care P5", "MH-P5-001"),
            ("prov-p5-2", "local|prov2-p5", "Backup Care P5", "MH-P5-002"),
        ):
            db.add(
                ProviderRecordORM(
                    id=pid,
                    name=name,
                    provider_type="home_care",
                    verification_status="verified",
                    is_active=True,
                    user_id=sub,
                    capacity=1,
                    contact_json={"email": f"{pid}@example.in", "phone": "+919822001122"},
                    payload_json={
                        "id": pid,
                        "name": name,
                        "provider_type": "home_care",
                        "address": {
                            "street": "FC Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411004",
                        },
                        "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                        "languages": ["English", "Marathi"],
                        "availability": {"status": "accepting_referrals"},
                    },
                )
            )
            db.add(
                ProviderApplicationRecordORM(
                    auth0_subject=sub,
                    organization_name=name,
                    contact_name="Director",
                    contact_email=f"{pid}@example.in",
                    contact_phone="+919822001122",
                    license_number=lic,
                    license_authority="MNC",
                    profile_json={
                        "provider_type": "home_care",
                        "address": {
                            "street": "FC Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411004",
                        },
                        "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                        "languages": ["English", "Marathi"],
                    },
                    status="approved",
                    provider_id=pid,
                )
            )
        db.commit()


@pytest.fixture()
def phase5_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "false")
    monkeypatch.setenv("ENABLE_AVAILABILITY_CHECKS", "true")
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    _seed_phase5_data(session_factory)

    def override_get_db():
        session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


@pytest.fixture()
def phase5_file_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "phase5_concurrency.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "false")
    monkeypatch.setenv("ENABLE_AVAILABILITY_CHECKS", "true")
    clear_settings_cache()

    engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    _seed_phase5_data(session_factory)

    def override_get_db():
        session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_get_db
    yield session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def _create_patient_request(
    client: TestClient,
    *,
    email: str,
    provider_id: str,
    start: date,
    end: date,
) -> tuple[str, dict]:
    signup = client.post(
        "/auth/patient/signup",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Patient User"},
    )
    assert signup.status_code == 201
    token = signup.json()["access_token"]
    res = client.post(
        "/requests",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "provider_id": provider_id,
            "care_start_date": start.isoformat(),
            "care_end_date": end.isoformat(),
            "care_summary": "Post-op daytime home nursing care.",
            "consent_to_share": True,
            "patient_name": "Patient User",
            "patient_phone": "9822004455",
        },
    )
    assert res.status_code == 201
    return token, res.json()


def test_availability_profile_status_and_soft_warning_and_conflict_reassignment(
    phase5_client,
) -> None:
    test_client, session_factory = phase5_client
    start = date.today() + timedelta(days=5)
    end = start + timedelta(days=5)

    _p1_token, r1 = _create_patient_request(
        test_client, email="p1.avail@example.in", provider_id="prov-p5-1", start=start, end=end
    )
    p2_token, r2 = _create_patient_request(
        test_client,
        email="p2.avail@example.in",
        provider_id="prov-p5-1",
        start=start + timedelta(days=1),
        end=end + timedelta(days=1),
    )

    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p5@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    assert (
        test_client.post(
            f"/admin/requests/{r1['id']}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={},
        ).status_code
        == 200
    )

    # Overlapping dates show Booked until <end>; non-overlapping dates show Available
    booked_profile = test_client.get(
        f"/providers/prov-p5-1/public?start_date={start.isoformat()}&end_date={end.isoformat()}"
    )
    assert booked_profile.status_code == 200
    assert booked_profile.json()["availability_status"] == "booked_until"
    assert booked_profile.json()["booked_until"] == end.isoformat()

    free_profile = test_client.get(
        f"/providers/prov-p5-1/public?start_date={(end + timedelta(days=2)).isoformat()}"
    )
    assert free_profile.status_code == 200
    assert free_profile.json()["availability_status"] == "available"

    # Creating a 3rd request over booked dates still succeeds with soft availability_warning
    _p3_token, r3 = _create_patient_request(
        test_client, email="p3.avail@example.in", provider_id="prov-p5-1", start=start, end=end
    )
    assert r3["availability_warning"] is not None

    # Approving R2 conflicts -> 409, marks provider_unavailable, notifies patient & admin
    conflict = test_client.post(
        f"/admin/requests/{r2['id']}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={},
    )
    assert conflict.status_code == 409

    r2_detail = test_client.get(
        f"/requests/{r2['id']}",
        headers={"Authorization": f"Bearer {p2_token}"},
    )
    assert r2_detail.json()["status"] == "provider_unavailable"

    with session_factory() as db:
        admin_notifs = (
            db.query(InAppNotificationRecordORM)
            .filter_by(recipient_subject="local|admin-p5", notification_type="request_unavailable")
            .all()
        )
        assert len(admin_notifs) >= 1

    # Admin can reassign R2 to backup provider
    reassigned = test_client.post(
        f"/admin/requests/{r2['id']}/reassign",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"provider_id": "prov-p5-2", "note": "Moving to Backup Care P5."},
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["status"] == "sent_to_provider"
    assert reassigned.json()["provider_id"] == "prov-p5-2"


def test_waitlist_join_and_auto_notify_next_user_when_booking_frees(phase5_client) -> None:
    test_client, session_factory = phase5_client
    start = date.today() + timedelta(days=10)
    end = start + timedelta(days=4)

    _p1_token, r1 = _create_patient_request(
        test_client, email="holder.wl@example.in", provider_id="prov-p5-1", start=start, end=end
    )
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p5@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p5@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    assert (
        test_client.post(
            f"/admin/requests/{r1['id']}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={},
        ).status_code
        == 200
    )

    # Waitlist patient A and Waitlist patient B join waitlist for overlapping dates
    w1_signup = test_client.post(
        "/auth/patient/signup",
        json={"email": "wl.first@example.in", "password": "StrongPassword123!", "full_name": "W1"},
    ).json()
    w1_token = w1_signup["access_token"]
    w1_sub = w1_signup["user"]["subject"]

    w2_signup = test_client.post(
        "/auth/patient/signup",
        json={"email": "wl.second@example.in", "password": "StrongPassword123!", "full_name": "W2"},
    ).json()
    w2_token = w2_signup["access_token"]

    joined1 = test_client.post(
        "/providers/prov-p5-1/waitlist",
        headers={"Authorization": f"Bearer {w1_token}"},
        json={"care_start_date": start.isoformat(), "care_end_date": end.isoformat()},
    )
    assert joined1.status_code == 201
    assert joined1.json()["status"] == "waiting"

    joined2 = test_client.post(
        "/providers/prov-p5-1/waitlist",
        headers={"Authorization": f"Bearer {w2_token}"},
        json={"care_start_date": start.isoformat(), "care_end_date": end.isoformat()},
    )
    assert joined2.status_code == 201

    mine = test_client.get("/waitlists/mine", headers={"Authorization": f"Bearer {w1_token}"})
    assert mine.status_code == 200
    assert len(mine.json()) == 1

    # Provider rejects r1 -> slot opens -> first waiting user w1 is notified
    rejected = test_client.post(
        f"/provider/requests/{r1['id']}/respond",
        headers={"Authorization": f"Bearer {prov_token}"},
        json={"decision": "reject", "note": "Unable to cover shifts."},
    )
    assert rejected.status_code == 200

    mine_after = test_client.get("/waitlists/mine", headers={"Authorization": f"Bearer {w1_token}"})
    assert mine_after.json()[0]["status"] == "notified"
    assert mine_after.json()[0]["notified_at"] is not None

    w2_after = test_client.get("/waitlists/mine", headers={"Authorization": f"Bearer {w2_token}"})
    assert w2_after.json()[0]["status"] == "waiting"

    with session_factory() as db:
        notifs = (
            db.query(InAppNotificationRecordORM)
            .filter_by(recipient_subject=w1_sub, notification_type="waitlist_opening")
            .all()
        )
        assert len(notifs) == 1


def test_concurrent_provider_accepts_result_in_exactly_one_success(phase5_file_client) -> None:
    session_factory = phase5_file_client
    start = date.today() + timedelta(days=15)
    end = start + timedelta(days=3)

    with TestClient(app) as client:
        _, r1 = _create_patient_request(
            client, email="conc.1@example.in", provider_id="prov-p5-1", start=start, end=end
        )
        _, r2 = _create_patient_request(
            client, email="conc.2@example.in", provider_id="prov-p5-1", start=start, end=end
        )
        prov_token = client.post(
            "/auth/login",
            json={"email": "prov1.p5@zenkai.care", "password": "StrongPassword123!"},
        ).json()["access_token"]

    # Both requests have reached sent_to_provider (e.g., before capacity changed from 2 to 1)
    with session_factory() as db:
        for req_id in (r1["id"], r2["id"]):
            row = db.get(ReferralRecordORM, req_id)
            assert row is not None
            row.status = "sent_to_provider"
        db.commit()

    barrier = threading.Barrier(2)

    def _accept_request(req_id: str) -> int:
        with TestClient(app) as thread_client:
            barrier.wait(timeout=5)
            resp = thread_client.post(
                f"/provider/requests/{req_id}/respond",
                headers={"Authorization": f"Bearer {prov_token}"},
                json={"decision": "accept", "note": "Confirming concurrent booking."},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_accept_request, r1["id"])
        f2 = pool.submit(_accept_request, r2["id"])
        codes = sorted([f1.result(), f2.result()])

    assert codes == [200, 409]

    with session_factory() as db:
        statuses = sorted(
            [
                db.get(ReferralRecordORM, r1["id"]).status,
                db.get(ReferralRecordORM, r2["id"]).status,
            ]
        )
        assert statuses == ["accepted_by_provider", "provider_unavailable"]


def test_concurrent_admin_approvals_result_in_exactly_one_success(phase5_file_client) -> None:
    session_factory = phase5_file_client
    start = date.today() + timedelta(days=18)
    end = start + timedelta(days=3)

    with TestClient(app) as client:
        _, r1 = _create_patient_request(
            client, email="app.conc1@example.in", provider_id="prov-p5-1", start=start, end=end
        )
        _, r2 = _create_patient_request(
            client, email="app.conc2@example.in", provider_id="prov-p5-1", start=start, end=end
        )
        admin_token = client.post(
            "/auth/login",
            json={"email": "admin.p5@zenkai.care", "password": "StrongPassword123!"},
        ).json()["access_token"]

    barrier = threading.Barrier(2)

    def _approve_request(req_id: str) -> int:
        with TestClient(app) as thread_client:
            barrier.wait(timeout=5)
            resp = thread_client.post(
                f"/admin/requests/{req_id}/approve",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_approve_request, r1["id"])
        f2 = pool.submit(_approve_request, r2["id"])
        codes = sorted([f1.result(), f2.result()])

    assert codes == [200, 409]

    with session_factory() as db:
        statuses = sorted(
            [
                db.get(ReferralRecordORM, r1["id"]).status,
                db.get(ReferralRecordORM, r2["id"]).status,
            ]
        )
        assert statuses == ["provider_unavailable", "sent_to_provider"]


def test_disable_availability_checks_flag_allows_overlapping_accepts(
    phase5_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, _ = phase5_client
    monkeypatch.setenv("ENABLE_AVAILABILITY_CHECKS", "false")
    clear_settings_cache()

    start = date.today() + timedelta(days=20)
    end = start + timedelta(days=2)
    _, r1 = _create_patient_request(
        test_client, email="flag.1@example.in", provider_id="prov-p5-1", start=start, end=end
    )
    _, r2 = _create_patient_request(
        test_client, email="flag.2@example.in", provider_id="prov-p5-1", start=start, end=end
    )
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p5@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p5@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    for req_id in (r1["id"], r2["id"]):
        assert (
            test_client.post(
                f"/admin/requests/{req_id}/approve",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={},
            ).status_code
            == 200
        )
        assert (
            test_client.post(
                f"/provider/requests/{req_id}/respond",
                headers={"Authorization": f"Bearer {prov_token}"},
                json={"decision": "accept"},
            ).status_code
            == 200
        )
