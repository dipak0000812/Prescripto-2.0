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
    InAppNotificationRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    UserRecordORM,
)
from app.main import app
from app.security.auth import hash_password


@pytest.fixture()
def phase2_client(monkeypatch: pytest.MonkeyPatch):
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
        db.add(
            UserRecordORM(
                auth0_subject="local|admin-p2",
                email="admin.p2@zenkai.care",
                display_name="Admin P2",
                roles_json=["admin"],
                password_hash=hash_password("StrongPassword123!"),
                is_active=True,
            )
        )
        db.add(
            UserRecordORM(
                auth0_subject="local|prov-p2",
                email="prov.p2@zenkai.care",
                display_name="Sahyadri Admin",
                roles_json=["provider_applicant", "provider"],
                password_hash=hash_password("StrongPassword123!"),
                is_active=True,
            )
        )
        db.add(
            ProviderRecordORM(
                id="prov-verified-p2",
                name="Sahyadri Verified Care",
                provider_type="home_care",
                verification_status="verified",
                is_active=True,
                user_id="local|prov-p2",
                capacity=2,
                bio="Specialized post-stroke and dementia home care team across Pune.",
                service_areas_json=["Pune", "Kothrud", "Deccan"],
                contact_json={
                    "email": "care@sahyadri.example.in",
                    "phone": "+919822001122",
                    "name": "Ananya",
                },
                payload_json={
                    "id": "prov-verified-p2",
                    "name": "Sahyadri Verified Care",
                    "provider_type": "home_care",
                    "address": {
                        "street": "Paud Rd",
                        "city": "Pune",
                        "state": "Maharashtra",
                        "postal_code": "411038",
                    },
                    "service_area_km": 20.0,
                    "care_levels": ["post_stroke", "dementia"],
                    "supports": {"mobility": True, "medication_management": True},
                    "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                    "payment_options": ["monthly", "upi"],
                    "languages": ["Marathi", "Hindi", "English"],
                    "amenities": ["nurse_on_call"],
                    "availability": {"status": "accepting_referrals"},
                },
            )
        )
        db.add(
            ProviderApplicationRecordORM(
                id="app-verified-p2",
                auth0_subject="local|prov-p2",
                organization_name="Sahyadri Verified Care",
                contact_name="Ananya",
                contact_email="care@sahyadri.example.in",
                contact_phone="+919822001122",
                license_number="MH-PN-22001",
                license_authority="MNC",
                profile_json={
                    "provider_type": "home_care",
                    "address": {
                        "street": "Paud Rd",
                        "city": "Pune",
                        "state": "Maharashtra",
                        "postal_code": "411038",
                    },
                    "service_area_km": 20.0,
                    "care_levels": ["post_stroke"],
                    "supports": {"mobility": True},
                    "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                    "payment_options": ["monthly"],
                    "languages": ["Marathi"],
                    "amenities": [],
                    "availability": {"status": "accepting_referrals"},
                },
                status="approved",
                provider_id="prov-verified-p2",
            )
        )
        db.add(
            ProviderRecordORM(
                id="prov-unverified-p2",
                name="Pending Hidden Provider",
                provider_type="home_care",
                verification_status="unverified",
                is_active=False,
                payload_json={
                    "id": "prov-unverified-p2",
                    "name": "Pending Hidden Provider",
                    "provider_type": "home_care",
                    "address": {
                        "street": "MG Rd",
                        "city": "Mumbai",
                        "state": "Maharashtra",
                        "postal_code": "400001",
                    },
                    "pricing": {"monthly_min": 18000, "monthly_max": 28000},
                    "languages": ["English"],
                    "availability": {"status": "accepting_referrals"},
                },
            )
        )
        db.commit()

    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def test_patient_signup_only_allows_patient_and_sets_session(phase2_client) -> None:
    test_client, _ = phase2_client

    for disallowed in ("admin", "staff", "provider", "provider_applicant"):
        res = test_client.post(
            "/auth/patient/signup",
            json={
                "email": f"{disallowed}@example.in",
                "password": "StrongPassword123!",
                "full_name": "Invalid Role User",
                "role": disallowed,
            },
        )
        assert res.status_code == 422

    ok = test_client.post(
        "/auth/patient/signup",
        json={
            "email": "Patient.One@Example.IN",
            "password": "StrongPassword123!",
            "full_name": "Asha Patient",
        },
    )
    assert ok.status_code == 201
    body = ok.json()
    assert body["user"]["email"] == "patient.one@example.in"
    assert body["user"]["roles"] == ["patient"]
    assert "create:care_requests" in body["user"]["permissions"]

    me = test_client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["roles"] == ["patient"]


def test_public_provider_discovery_and_profile_hide_unverified(phase2_client) -> None:
    test_client, _ = phase2_client

    listed = test_client.get("/providers/public?city=Pune&care_type=home_care")
    assert listed.status_code == 200
    items = listed.json()
    assert len(items) == 1
    assert items[0]["id"] == "prov-verified-p2"
    assert items[0]["verified"] is True
    assert items[0]["bio"].startswith("Specialized post-stroke")
    assert items[0]["availability_status"] == "available"
    assert items[0]["capacity"] == 2
    assert items[0]["contact_email"] == "care@sahyadri.example.in"

    profile = test_client.get("/providers/prov-verified-p2/public")
    assert profile.status_code == 200
    assert profile.json()["name"] == "Sahyadri Verified Care"

    hidden = test_client.get("/providers/prov-unverified-p2/public")
    assert hidden.status_code == 404


def test_patient_request_creation_ownership_visibility_withdraw_and_tracking(phase2_client) -> None:
    test_client, session_factory = phase2_client

    start = date.today() + timedelta(days=2)
    end = start + timedelta(days=7)
    payload = {
        "provider_id": "prov-verified-p2",
        "care_start_date": start.isoformat(),
        "care_end_date": end.isoformat(),
        "care_summary": "Need daytime physiotherapy and medication reminders for my grandfather.",
        "consent_to_share": True,
        "patient_name": "Rohan Joshi",
        "patient_phone": "9822001199",
    }

    # Unauthenticated -> 401
    assert test_client.post("/requests", json=payload).status_code == 401

    # Provider cannot submit patient requests -> 403
    prov_login = test_client.post(
        "/auth/login",
        json={"email": "prov.p2@zenkai.care", "password": "StrongPassword123!"},
    )
    prov_token = prov_login.json()["access_token"]
    assert (
        test_client.post(
            "/requests",
            headers={"Authorization": f"Bearer {prov_token}"},
            json=payload,
        ).status_code
        == 403
    )

    # Patient A signs up and submits request
    patient_a = test_client.post(
        "/auth/patient/signup",
        json={
            "email": "rohan.a@example.in",
            "password": "StrongPassword123!",
            "full_name": "Rohan Joshi",
        },
    ).json()
    a_token = patient_a["access_token"]

    # Bad consent or inverted dates fail validation
    assert (
        test_client.post(
            "/requests",
            headers={"Authorization": f"Bearer {a_token}"},
            json={**payload, "consent_to_share": False},
        ).status_code
        == 422
    )
    assert (
        test_client.post(
            "/requests",
            headers={"Authorization": f"Bearer {a_token}"},
            json={**payload, "care_end_date": (start - timedelta(days=1)).isoformat()},
        ).status_code
        == 422
    )

    created = test_client.post(
        "/requests",
        headers={"Authorization": f"Bearer {a_token}"},
        json=payload,
    )
    assert created.status_code == 201
    req = created.json()
    assert req["request_code"].startswith("ZK-")
    assert len(req["request_code"]) == len("ZK-2026-000001")
    assert req["tracking_code"].startswith("ZNK-")
    assert req["status"] == "submitted"
    assert req["can_withdraw"] is True
    assert req["events"][0]["event"] == "submitted"
    assert req["events"][0]["actor_role"] == "patient"

    # Admin notification created
    with session_factory() as db:
        admin_notifs = (
            db.query(InAppNotificationRecordORM)
            .filter_by(recipient_subject="local|admin-p2", resource_id=req["id"])
            .all()
        )
        assert len(admin_notifs) == 1

    # Provider inbox & provider detail MUST NOT expose pre-approval 'submitted' requests
    assert (
        test_client.get(
            "/provider/referrals",
            headers={"Authorization": f"Bearer {prov_token}"},
        ).json()
        == []
    )
    assert (
        test_client.get(
            f"/requests/{req['id']}",
            headers={"Authorization": f"Bearer {prov_token}"},
        ).status_code
        == 403
    )

    # Patient B cannot inspect or withdraw Patient A's request -> 403
    patient_b = test_client.post(
        "/auth/patient/signup",
        json={
            "email": "other.b@example.in",
            "password": "StrongPassword123!",
            "full_name": "Other User",
        },
    ).json()
    b_token = patient_b["access_token"]
    assert (
        test_client.get(
            f"/requests/{req['id']}",
            headers={"Authorization": f"Bearer {b_token}"},
        ).status_code
        == 403
    )
    assert (
        test_client.post(
            f"/requests/{req['id']}/withdraw",
            headers={"Authorization": f"Bearer {b_token}"},
        ).status_code
        == 403
    )
    assert (
        test_client.get(
            "/requests/mine",
            headers={"Authorization": f"Bearer {b_token}"},
        ).json()
        == []
    )

    # Admin can inspect any request
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p2@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    admin_detail = test_client.get(
        f"/requests/{req['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_detail.status_code == 200
    assert admin_detail.json()["request_code"] == req["request_code"]

    # Public tracking lookup works by ZK-... request_code and hides PII
    tracked = test_client.get(f"/requests/status?code={req['request_code']}")
    assert tracked.status_code == 200
    tracked_json = tracked.json()
    assert tracked_json["request_code"] == req["request_code"]
    assert tracked_json["status"] == "submitted"
    assert tracked_json["provider_name"] == "Sahyadri Verified Care"
    serialized = json.dumps(tracked_json).lower()
    assert "rohan" not in serialized
    assert "9822001199" not in serialized

    # Patient A lists & withdraws their request
    mine = test_client.get("/requests/mine", headers={"Authorization": f"Bearer {a_token}"})
    assert mine.status_code == 200
    assert len(mine.json()) == 1

    withdrawn = test_client.post(
        f"/requests/{req['id']}/withdraw",
        headers={"Authorization": f"Bearer {a_token}"},
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"
    assert withdrawn.json()["events"][-1]["event"] == "withdrawn"

    # Re-withdrawing fails 409
    assert (
        test_client.post(
            f"/requests/{req['id']}/withdraw",
            headers={"Authorization": f"Bearer {a_token}"},
        ).status_code
        == 409
    )


def test_cli_create_admin_command_creates_admin(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import cli

    db_path = tmp_path / "cli_admin.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{db_path.as_posix()}")
    clear_settings_cache()

    cli.create_admin(
        email="root.admin@zenkai.care",
        full_name="Root Admin",
        password="AdminPassword123!",
    )
    from app.db.database import get_session_factory

    with get_session_factory()() as db:
        user = db.query(UserRecordORM).filter_by(email="root.admin@zenkai.care").one_or_none()
        assert user is not None
        assert "admin" in user.roles_json
    clear_settings_cache()
