import secrets

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.main import app


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    testing_session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        session = testing_session_factory()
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
        yield test_client, testing_session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def test_signup_provider_sets_cookie_and_returns_me(client) -> None:
    test_client, _session_factory = client
    response = test_client.post(
        "/auth/signup",
        json={
            "email": "Asha.Patil@Example.IN",
            "password": "StrongPassword123",
            "full_name": "Asha Patil",
            "role": "provider_applicant",
        },
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["access_token"]
    assert payload["token_type"] == "bearer"
    assert payload["user"]["email"] == "asha.patil@example.in"
    assert payload["user"]["name"] == "Asha Patil"
    assert payload["user"]["roles"] == ["provider_applicant"]
    assert "submit:provider_application" in payload["user"]["permissions"]

    set_cookie = response.headers["set-cookie"].lower()
    assert "zenkai_auth_token=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    me_response = test_client.get("/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["email"] == "asha.patil@example.in"
    assert me_response.json()["roles"] == ["provider_applicant"]


def test_signup_rejects_disallowed_and_privileged_roles(client) -> None:
    test_client, _session_factory = client
    for role in ("patient", "admin", "staff", "provider"):
        response = test_client.post(
            "/auth/signup",
            json={
                "email": f"{role}@example.in",
                "password": "StrongPassword123",
                "full_name": "Disallowed Role Attempt",
                "role": role,
            },
        )
        assert response.status_code == 422


def test_signup_duplicate_email_is_rejected(client) -> None:
    test_client, _session_factory = client
    body = {
        "email": "provider.org@example.in",
        "password": "StrongPassword123",
        "full_name": "Provider Org",
        "role": "provider_applicant",
    }
    first = test_client.post("/auth/signup", json=body)
    assert first.status_code == 201

    duplicate = test_client.post(
        "/auth/signup",
        json={**body, "email": "PROVIDER.ORG@example.in"},
    )
    assert duplicate.status_code == 400
    assert duplicate.json()["detail"] == "An account with this email already exists"


def test_login_logout_and_invalid_credentials(client) -> None:
    test_client, _session_factory = client
    signup = test_client.post(
        "/auth/signup",
        json={
            "email": "provider@example.in",
            "password": "StrongPassword123",
            "full_name": "Seva Care",
            "role": "provider_applicant",
        },
    )
    assert signup.status_code == 201
    assert test_client.post("/auth/logout").status_code == 200
    assert test_client.get("/auth/me").status_code == 401

    bad_password = test_client.post(
        "/auth/login",
        json={"email": "provider@example.in", "password": "WrongPassword999"},
    )
    assert bad_password.status_code == 401
    assert bad_password.json()["detail"] == "Invalid email or password"

    unknown_email = test_client.post(
        "/auth/login",
        json={"email": "missing@example.in", "password": "StrongPassword123"},
    )
    assert unknown_email.status_code == 401
    assert unknown_email.json()["detail"] == "Invalid email or password"

    login = test_client.post(
        "/auth/login",
        json={"email": "PROVIDER@example.in", "password": "StrongPassword123"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["roles"] == ["provider_applicant"]
    assert "submit:provider_application" in login.json()["user"]["permissions"]

    me = test_client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["roles"] == ["provider_applicant"]


def test_cookie_and_bearer_auth_enforce_role_permissions(client) -> None:
    test_client, session_factory = client
    from app.db.tables import UserRecordORM
    from app.security.auth import hash_password

    with session_factory() as db:
        db.add(
            UserRecordORM(
                auth0_subject="local|legacy-patient-test",
                email="patient.profile@example.in",
                display_name="Patient User",
                roles_json=["patient"],
                password_hash=hash_password("StrongPassword123"),
                is_active=True,
            )
        )
        db.commit()

    login_res = test_client.post(
        "/auth/login",
        json={"email": "patient.profile@example.in", "password": "StrongPassword123"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    profile = {
        "display_name": "Patient User",
        "phone": "+919876543210",
        "relationship_to_recipient": "daughter",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411038",
    }
    put_res = test_client.put("/account/patient-profile", json=profile)
    assert put_res.status_code == 200
    assert test_client.get("/admin/dashboard").status_code == 403

    test_client.post("/auth/logout")
    assert test_client.get("/account/patient-profile").status_code == 401

    bearer_res = test_client.get(
        "/account/patient-profile",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert bearer_res.status_code == 200
    assert bearer_res.json() == profile


def test_patient_profile_normalizes_formatted_phone_and_padded_postal_code(client) -> None:
    test_client, session_factory = client
    from app.db.tables import UserRecordORM
    from app.security.auth import hash_password

    with session_factory() as db:
        db.add(
            UserRecordORM(
                auth0_subject="local|norm-patient-test",
                email="formatted.profile@example.in",
                display_name="Om Patil",
                roles_json=["patient"],
                password_hash=hash_password("StrongPassword123"),
                is_active=True,
            )
        )
        db.commit()

    login_res = test_client.post(
        "/auth/login",
        json={"email": "formatted.profile@example.in", "password": "StrongPassword123"},
    )
    assert login_res.status_code == 200

    put_res = test_client.put(
        "/account/patient-profile",
        json={
            "display_name": "  Om Patil  ",
            "phone": "09876543210",
            "relationship_to_recipient": "son",
            "city": "Pune",
            "state": "Maharashtra",
            "postal_code": " 411038 ",
        },
    )
    assert put_res.status_code == 200
    assert put_res.json() == {
        "display_name": "Om Patil",
        "phone": "+919876543210",
        "relationship_to_recipient": "son",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411038",
    }

    formatted_res = test_client.put(
        "/account/patient-profile",
        json={
            "display_name": "Om Patil",
            "phone": "+91 (9876) 543210",
            "relationship_to_recipient": "son",
            "city": "Pune",
            "state": "Maharashtra",
            "postal_code": "411038",
        },
    )
    assert formatted_res.status_code == 200
    assert formatted_res.json()["phone"] == "+919876543210"


def _create_verified_pune_provider(test_client: TestClient, session_factory) -> tuple[str, str]:
    from app.db.tables import UserRecordORM
    from app.security.auth import hash_password

    prov_signup = test_client.post(
        "/auth/signup",
        json={
            "email": "new.pune.care@example.in",
            "password": "StrongPassword123",
            "full_name": "Sahyadri Real Care",
            "role": "provider_applicant",
        },
    )
    assert prov_signup.status_code == 201
    prov_token = prov_signup.json()["access_token"]

    app_res = test_client.post(
        "/provider-applications",
        headers={"Authorization": f"Bearer {prov_token}"},
        json={
            "organization_name": "Naya Pune Real Home Care",
            "contact_name": "Dr. Meera Joshi",
            "contact_email": "meera@nayapune.example.in",
            "contact_phone": "+919822001122",
            "license_number": "MH-PUNE-99881",
            "license_authority": "Maharashtra Nursing Council",
            "profile": {
                "provider_type": "home_care",
                "address": {
                    "street": "42 Paud Road",
                    "city": "Pune",
                    "state": "MH",
                    "postal_code": "411038",
                },
                "service_area_km": 20,
                "care_levels": ["home_care", "skilled_nursing"],
                "supports": {
                    "bathing": True,
                    "dressing": True,
                    "toileting": True,
                    "mobility": True,
                    "medication_management": True,
                    "memory_support": False,
                    "two_person_transfer": False,
                    "overnight_supervision": True,
                },
                "pricing": {"monthly_min": 20000, "monthly_max": 32000},
                "payment_options": ["private_pay"],
                "languages": ["Marathi", "Hindi", "English"],
                "amenities": [],
                "availability": {"status": "accepting_referrals"},
            },
        },
    )
    assert app_res.status_code == 201
    application_id = app_res.json()["id"]

    with session_factory() as db:
        db.add(
            UserRecordORM(
                auth0_subject="local|admin-reviewer",
                email="reviewer@zenkai.care",
                display_name="Reviewer",
                roles_json=["admin"],
                password_hash=hash_password("StrongPassword123"),
                is_active=True,
            )
        )
        db.commit()

    admin_login = test_client.post(
        "/auth/login",
        json={"email": "reviewer@zenkai.care", "password": "StrongPassword123"},
    )
    assert admin_login.status_code == 200
    admin_token = admin_login.json()["access_token"]

    approved = test_client.post(
        f"/admin/provider-applications/{application_id}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "verification_notes": (
                "Verified MH-PUNE-99881 against Maharashtra Nursing Council registry."
            )
        },
    )
    assert approved.status_code == 200
    provider_id = approved.json()["provider_id"]
    assert provider_id
    return provider_id, prov_token


def test_newly_approved_verified_provider_is_recommended_above_mock_demo_providers(client) -> None:
    test_client, session_factory = client
    from app.demo.walkthrough import load_demo_script
    from app.services.provider_loader import load_providers_from_seed

    with session_factory() as db:
        load_providers_from_seed(db)
        db.commit()

    provider_id, _prov_token = _create_verified_pune_provider(test_client, session_factory)

    session_id = test_client.post("/sessions").json()["session_id"]
    for message in load_demo_script()["user_messages"]:
        res = test_client.post(f"/sessions/{session_id}/messages", json={"content": message})
        assert res.status_code == 200

    detail = test_client.get(f"/sessions/{session_id}").json()
    matches = detail["matches"]
    assert matches
    assert any(
        m["provider_id"] == provider_id and m["verification_status"] == "verified" for m in matches
    )
    assert matches[0]["provider_id"] == provider_id


def test_local_guest_patient_referral_to_verified_provider_reaches_inbox(
    client,
) -> None:
    test_client, session_factory = client
    from app.demo.walkthrough import load_demo_script

    provider_id, prov_token = _create_verified_pune_provider(test_client, session_factory)
    test_client.cookies.clear()

    session_id = test_client.post("/sessions").json()["session_id"]
    for message in load_demo_script()["user_messages"]:
        msg_res = test_client.post(f"/sessions/{session_id}/messages", json={"content": message})
        assert msg_res.status_code == 200

    sel = test_client.post(
        f"/sessions/{session_id}/select-provider",
        json={"provider_id": provider_id},
    )
    assert sel.status_code == 200

    confirmed = test_client.post(
        f"/sessions/{session_id}/confirm-referral",
        json={"share_consent": True, "send_directly": True},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "pending_provider_response"
    referral_id = confirmed.json()["reference_id"]
    tracking_code = confirmed.json()["tracking_code"]
    assert tracking_code

    inbox = test_client.get(
        "/provider/referrals",
        headers={"Authorization": f"Bearer {prov_token}"},
    )
    assert inbox.status_code == 200
    assert any(item["referral_id"] == referral_id for item in inbox.json())

    notifications = test_client.get(
        "/notifications",
        headers={"Authorization": f"Bearer {prov_token}"},
    )
    assert notifications.status_code == 200
    assert any(n["type"] == "new_provider_referral" for n in notifications.json()["items"])

    accepted = test_client.post(
        f"/provider/referrals/{referral_id}/respond",
        headers={"Authorization": f"Bearer {prov_token}"},
        json={
            "status": "provider_accepted",
            "response": "We can start home nursing care in Pune tomorrow morning.",
        },
    )
    assert accepted.status_code == 200

    tracked = test_client.get(f"/requests/status?code={tracking_code}")
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "accepted"
