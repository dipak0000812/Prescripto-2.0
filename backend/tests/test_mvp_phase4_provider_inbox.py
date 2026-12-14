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
def phase4_client(monkeypatch: pytest.MonkeyPatch):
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
                    auth0_subject="local|admin-p4",
                    email="admin.p4@zenkai.care",
                    display_name="Admin P4",
                    roles_json=["admin"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov1-p4",
                    email="prov1.p4@zenkai.care",
                    display_name="Provider One",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov2-p4",
                    email="prov2.p4@zenkai.care",
                    display_name="Provider Two",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|unapproved-p4",
                    email="unapproved.p4@zenkai.care",
                    display_name="Pending Applicant",
                    roles_json=["provider_applicant"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
            ]
        )
        for pid, sub, name, lic in (
            ("prov-p4-1", "local|prov1-p4", "Karve Home Nursing P4", "MH-P4-001"),
            ("prov-p4-2", "local|prov2-p4", "Aundh Senior Support P4", "MH-P4-002"),
        ):
            db.add(
                ProviderRecordORM(
                    id=pid,
                    name=name,
                    provider_type="home_care",
                    verification_status="verified",
                    is_active=True,
                    user_id=sub,
                    capacity=3,
                    contact_json={"email": f"{pid}@example.in", "phone": "+919822001122"},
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
                        "pricing": {"monthly_min": 18000, "monthly_max": 32000},
                        "languages": ["Marathi", "English"],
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
                            "street": "Main Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411038",
                        },
                        "pricing": {"monthly_min": 18000, "monthly_max": 32000},
                        "languages": ["Marathi", "English"],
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


def _create_patient_request(
    test_client: TestClient, *, email: str, provider_id: str
) -> tuple[str, dict]:
    signup = test_client.post(
        "/auth/patient/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Sunita Deshmukh",
        },
    ).json()
    token = signup["access_token"]
    start = date.today() + timedelta(days=4)
    res = test_client.post(
        "/requests",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "provider_id": provider_id,
            "care_start_date": start.isoformat(),
            "care_end_date": (start + timedelta(days=4)).isoformat(),
            "care_summary": "Needs daytime dementia companionship and assistance.",
            "consent_to_share": True,
            "patient_name": "Sunita Deshmukh",
            "patient_phone": "9822003344",
        },
    )
    assert res.status_code == 201
    return token, res.json()


def test_provider_inbox_visibility_and_rbac(phase4_client) -> None:
    test_client, _ = phase4_client
    assert test_client.get("/provider/requests").status_code == 401

    patient_token, req = _create_patient_request(
        test_client, email="sunita.p4@example.in", provider_id="prov-p4-1"
    )
    prov1_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p4@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov2_token = test_client.post(
        "/auth/login",
        json={"email": "prov2.p4@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    unapproved_token = test_client.post(
        "/auth/login",
        json={"email": "unapproved.p4@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p4@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    # Patient, Admin, and unapproved applicant -> 403
    for tok in (patient_token, admin_token, unapproved_token):
        assert (
            test_client.get(
                "/provider/requests",
                headers={"Authorization": f"Bearer {tok}"},
            ).status_code
            == 403
        )

    # Pre-approval: Provider 1 MUST NOT see submitted requests yet
    assert (
        test_client.get(
            "/provider/requests",
            headers={"Authorization": f"Bearer {prov1_token}"},
        ).json()
        == []
    )
    assert (
        test_client.get(
            f"/provider/requests/{req['id']}",
            headers={"Authorization": f"Bearer {prov1_token}"},
        ).status_code
        == 403
    )

    # Admin approves -> now Provider 1 sees it, Provider 2 does not
    assert (
        test_client.post(
            f"/admin/requests/{req['id']}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={},
        ).status_code
        == 200
    )

    inbox1 = test_client.get(
        "/provider/requests",
        headers={"Authorization": f"Bearer {prov1_token}"},
    )
    assert inbox1.status_code == 200
    assert [item["id"] for item in inbox1.json()] == [req["id"]]

    inbox2 = test_client.get(
        "/provider/requests",
        headers={"Authorization": f"Bearer {prov2_token}"},
    )
    assert inbox2.status_code == 200
    assert inbox2.json() == []

    # Ownership check blocks Provider 2 from reading/seeing/responding
    assert (
        test_client.get(
            f"/provider/requests/{req['id']}",
            headers={"Authorization": f"Bearer {prov2_token}"},
        ).status_code
        == 403
    )
    assert (
        test_client.post(
            f"/provider/requests/{req['id']}/seen",
            headers={"Authorization": f"Bearer {prov2_token}"},
        ).status_code
        == 403
    )
    assert (
        test_client.post(
            f"/provider/requests/{req['id']}/respond",
            headers={"Authorization": f"Bearer {prov2_token}"},
            json={"decision": "accept"},
        ).status_code
        == 403
    )


def test_provider_seen_accept_and_reject_with_notifications_and_timeline(phase4_client) -> None:
    test_client, session_factory = phase4_client
    patient_token, req_accept = _create_patient_request(
        test_client, email="sunita.acc@example.in", provider_id="prov-p4-1"
    )
    _pt2, req_reject = _create_patient_request(
        test_client, email="sunita.rej@example.in", provider_id="prov-p4-1"
    )

    prov1_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p4@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p4@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    for req_id in (req_accept["id"], req_reject["id"]):
        test_client.post(
            f"/admin/requests/{req_id}/seen",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert (
            test_client.post(
                f"/admin/requests/{req_id}/approve",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={},
            ).status_code
            == 200
        )

    # Provider marks seen -> seen_by_provider
    seen = test_client.post(
        f"/provider/requests/{req_accept['id']}/seen",
        headers={"Authorization": f"Bearer {prov1_token}"},
    )
    assert seen.status_code == 200
    assert seen.json()["status"] == "seen_by_provider"
    assert seen.json()["seen_by_provider_at"] is not None

    # Provider accepts with optional blank note
    accepted = test_client.post(
        f"/provider/requests/{req_accept['id']}/respond",
        headers={"Authorization": f"Bearer {prov1_token}"},
        json={"decision": "accept"},
    )
    assert accepted.status_code == 200
    acc_data = accepted.json()
    assert acc_data["status"] == "accepted_by_provider"
    assert acc_data["responded_at"] is not None
    assert [e["event"] for e in acc_data["events"]] == [
        "submitted",
        "seen_by_admin",
        "approved_by_admin",
        "sent_to_provider",
        "seen_by_provider",
        "accepted_by_provider",
    ]

    # Re-responding fails 409
    assert (
        test_client.post(
            f"/provider/requests/{req_accept['id']}/respond",
            headers={"Authorization": f"Bearer {prov1_token}"},
            json={"decision": "reject", "note": "Too late"},
        ).status_code
        == 409
    )

    # Provider rejects second request directly from sent_to_provider with note
    rejected = test_client.post(
        f"/provider/requests/{req_reject['id']}/respond",
        headers={"Authorization": f"Bearer {prov1_token}"},
        json={"decision": "reject", "note": "All daytime dementia slots are paused."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected_by_provider"
    assert rejected.json()["events"][-1]["notes"] == "All daytime dementia slots are paused."

    with session_factory() as db:
        actions = {
            row.action
            for row in db.query(AuditLogRecordORM)
            .filter(AuditLogRecordORM.target_id.in_([req_accept["id"], req_reject["id"]]))
            .all()
        }
        assert {"accept_request", "reject_request"} <= actions
        admin_notifs = (
            db.query(InAppNotificationRecordORM)
            .filter_by(recipient_subject="local|admin-p4", resource_id=req_accept["id"])
            .all()
        )
        assert any(n.notification_type == "provider_response" for n in admin_notifs)

    mine = test_client.get("/requests/mine", headers={"Authorization": f"Bearer {patient_token}"})
    assert mine.json()[0]["status"] == "accepted_by_provider"

    tracked = test_client.get(f"/requests/status?code={req_reject['request_code']}")
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "rejected"
    assert "sunita" not in json.dumps(tracked.json()).lower()
