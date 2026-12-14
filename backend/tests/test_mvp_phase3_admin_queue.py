import json
import secrets
from datetime import date, timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import (
    AuditLogRecordORM,
    InAppNotificationRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    UserRecordORM,
)
from app.main import app
from app.security.auth import hash_password


@pytest.fixture()
def phase3_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "false")
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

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

    with session_factory() as db:
        db.add_all(
            [
                UserRecordORM(
                    auth0_subject="local|admin-p3",
                    email="admin.p3@zenkai.care",
                    display_name="Admin P3",
                    roles_json=["admin"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov1-p3",
                    email="prov1.p3@zenkai.care",
                    display_name="Provider One",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov2-p3",
                    email="prov2.p3@zenkai.care",
                    display_name="Provider Two",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
            ]
        )
        for pid, sub, name, license_no in (
            ("prov-p3-1", "local|prov1-p3", "Sahyadri Nursing P3", "MH-P3-001"),
            ("prov-p3-2", "local|prov2-p3", "Deccan Rehab P3", "MH-P3-002"),
        ):
            db.add(
                ProviderRecordORM(
                    id=pid,
                    name=name,
                    provider_type="home_care",
                    verification_status="verified",
                    is_active=True,
                    user_id=sub,
                    capacity=2,
                    contact_json={"email": f"{pid}@example.in", "phone": "+919822001100"},
                    payload_json={
                        "id": pid,
                        "name": name,
                        "provider_type": "home_care",
                        "address": {
                            "street": "Main Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411038",
                        },
                        "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                        "languages": ["English", "Hindi"],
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
                    contact_phone="+919822001100",
                    license_number=license_no,
                    license_authority="MNC",
                    profile_json={
                        "provider_type": "home_care",
                        "address": {
                            "street": "Main Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411038",
                        },
                        "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                        "languages": ["English", "Hindi"],
                    },
                    status="approved",
                    provider_id=pid,
                )
            )
        db.commit()

    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def _signup_patient_and_submit(
    test_client: TestClient, *, email: str, provider_id: str
) -> tuple[str, dict]:
    signup = test_client.post(
        "/auth/patient/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Meera Nair",
        },
    )
    assert signup.status_code == 201
    token = signup.json()["access_token"]
    start = date.today() + timedelta(days=3)
    res = test_client.post(
        "/requests",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "provider_id": provider_id,
            "care_start_date": start.isoformat(),
            "care_end_date": (start + timedelta(days=5)).isoformat(),
            "care_summary": "Post-discharge physiotherapy and vitals monitoring.",
            "consent_to_share": True,
            "patient_name": "Meera Nair",
            "patient_phone": "9822002211",
        },
    )
    assert res.status_code == 201
    return token, res.json()


def test_admin_request_queue_rbac_and_filters(phase3_client) -> None:
    test_client, _ = phase3_client
    assert test_client.get("/admin/requests").status_code == 401
    patient_token, req = _signup_patient_and_submit(
        test_client, email="meera.q@example.in", provider_id="prov-p3-1"
    )
    prov_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p3@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p3@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    # Patient / provider -> 403
    assert (
        test_client.get(
            "/admin/requests",
            headers={"Authorization": f"Bearer {patient_token}"},
        ).status_code
        == 403
    )
    assert (
        test_client.get(
            "/admin/requests",
            headers={"Authorization": f"Bearer {prov_token}"},
        ).status_code
        == 403
    )
    assert (
        test_client.post(
            f"/admin/requests/{req['id']}/approve",
            headers={"Authorization": f"Bearer {prov_token}"},
            json={},
        ).status_code
        == 403
    )

    listed = test_client.get(
        f"/admin/requests?status=submitted&q={req['request_code']}&page=1",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == req["id"]

    detail = test_client.get(
        f"/admin/requests/{req['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert detail.status_code == 200
    assert detail.json()["request_code"] == req["request_code"]


def test_admin_seen_approve_forwards_to_provider_and_audits(phase3_client) -> None:
    test_client, session_factory = phase3_client
    patient_token, req = _signup_patient_and_submit(
        test_client, email="meera.app@example.in", provider_id="prov-p3-1"
    )
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p3@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    seen = test_client.post(
        f"/admin/requests/{req['id']}/seen",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert seen.status_code == 200
    assert seen.json()["status"] == "seen_by_admin"
    assert seen.json()["seen_by_admin_at"] is not None

    approved = test_client.post(
        f"/admin/requests/{req['id']}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"note": "Care dates and consent verified."},
    )
    assert approved.status_code == 200
    app_data = approved.json()
    assert app_data["status"] == "sent_to_provider"
    assert [e["event"] for e in app_data["events"]] == [
        "submitted",
        "seen_by_admin",
        "approved_by_admin",
        "sent_to_provider",
    ]

    # Duplicate decision blocked with 409
    assert (
        test_client.post(
            f"/admin/requests/{req['id']}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={},
        ).status_code
        == 409
    )

    with session_factory() as db:
        actions = {
            row.action for row in db.query(AuditLogRecordORM).filter_by(target_id=req["id"]).all()
        }
        assert {"mark_request_seen", "approve_request"} <= actions
        prov_notifs = (
            db.query(InAppNotificationRecordORM)
            .filter_by(recipient_subject="local|prov1-p3", resource_id=req["id"])
            .all()
        )
        assert len(prov_notifs) >= 1

    # Patient sees full updated timeline
    mine = test_client.get("/requests/mine", headers={"Authorization": f"Bearer {patient_token}"})
    assert mine.json()[0]["status"] == "sent_to_provider"


def test_admin_reject_requires_reason_and_updates_public_tracking(phase3_client) -> None:
    test_client, session_factory = phase3_client
    _pt, req = _signup_patient_and_submit(
        test_client, email="meera.rej@example.in", provider_id="prov-p3-1"
    )
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p3@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    assert (
        test_client.post(
            f"/admin/requests/{req['id']}/reject",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"reason": "   "},
        ).status_code
        == 422
    )

    rejected = test_client.post(
        f"/admin/requests/{req['id']}/reject",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Incomplete care address details for selected service radius."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected_by_admin"
    assert (
        rejected.json()["admin_decision_reason"]
        == "Incomplete care address details for selected service radius."
    )

    with session_factory() as db:
        assert (
            db.query(AuditLogRecordORM)
            .filter_by(target_id=req["id"], action="reject_request")
            .one_or_none()
            is not None
        )

    tracked = test_client.get(f"/requests/status?code={req['request_code']}")
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "rejected"
    assert "meera" not in json.dumps(tracked.json()).lower()


def test_admin_reassign_moves_request_to_new_verified_provider(phase3_client) -> None:
    test_client, session_factory = phase3_client
    _pt, req = _signup_patient_and_submit(
        test_client, email="meera.reas@example.in", provider_id="prov-p3-1"
    )
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p3@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    reassigned = test_client.post(
        f"/admin/requests/{req['id']}/reassign",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"provider_id": "prov-p3-2", "note": "Matched closer nursing team."},
    )
    assert reassigned.status_code == 200
    data = reassigned.json()
    assert data["provider_id"] == "prov-p3-2"
    assert data["status"] == "sent_to_provider"
    assert data["events"][-1]["event"] == "reassigned"

    with session_factory() as db:
        assert (
            db.query(AuditLogRecordORM)
            .filter_by(target_id=req["id"], action="reassign_request")
            .one_or_none()
            is not None
        )
        prov2_notifs = (
            db.query(InAppNotificationRecordORM)
            .filter_by(recipient_subject="local|prov2-p3", resource_id=req["id"])
            .all()
        )
        assert len(prov2_notifs) == 1
