import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.main import app
from app.security.auth0 import AuthPrincipal, get_current_principal


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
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
    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="provider-review-test",
        permissions=frozenset({"submit:provider_application", "manage:providers"}),
    )
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    clear_settings_cache()


@pytest.fixture()
def application_payload() -> dict:
    return {
        "organization_name": "Sahyadri Home Nursing",
        "contact_name": "Ananya Deshmukh",
        "contact_email": "care@example.in",
        "contact_phone": "9876543210",
        "website": "https://example.in",
        "license_number": "MH-PN-12345",
        "license_authority": "Maharashtra Nursing Council",
        "profile": {
            "provider_type": "home_care",
            "address": {
                "street": "Kothrud",
                "city": "Pune",
                "state": "Maharashtra",
                "postal_code": "411038",
            },
            "service_area_km": 20,
            "care_levels": ["post_stroke", "nursing"],
            "supports": {"mobility": True, "medication_management": True},
            "pricing": {"monthly_min": 18000, "monthly_max": 50000},
            "payment_options": ["monthly"],
            "languages": ["Marathi", "Hindi", "English"],
            "amenities": [],
            "availability": {"status": "available"},
        },
    }


def test_provider_application_requires_manual_approval_before_listing(
    client: TestClient,
    application_payload: dict,
) -> None:
    submitted = client.post("/provider-applications", json=application_payload)
    assert submitted.status_code == 201
    application = submitted.json()
    assert application["status"] == "pending_review"
    assert application["contact_phone"] == "+919876543210"

    assert client.get("/admin/providers").json() == []
    assert len(client.get("/admin/provider-applications").json()) == 1
    assert len(client.get("/provider-applications/mine").json()) == 1

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|independent-reviewer",
        permissions=frozenset({"manage:providers"}),
    )
    approved = client.post(
        f"/admin/provider-applications/{application['id']}/approve",
        json={"verification_notes": "License checked against the issuing council register."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["provider_id"]

    listings = client.get("/admin/providers").json()
    assert len(listings) == 1
    assert listings[0]["verification_status"] == "verified"
    assert listings[0]["contact_phone"] == "+919876543210"
    assert listings[0]["postal_code"] == "411038"

    deactivated = client.post(
        f"/admin/providers/{listings[0]['id']}/deactivate",
        json={"reason": "The organization requested a temporary listing suspension."},
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert client.get("/admin/providers").json()[0]["is_active"] is False

    duplicate_approval = client.post(
        f"/admin/provider-applications/{application['id']}/approve",
        json={"verification_notes": "Attempting an approval more than once."},
    )
    assert duplicate_approval.status_code == 409


def test_rejected_application_never_becomes_a_provider(
    client: TestClient,
    application_payload: dict,
) -> None:
    application = client.post("/provider-applications", json=application_payload).json()
    rejected = client.post(
        f"/admin/provider-applications/{application['id']}/reject",
        json={"reason": "The submitted license details could not be verified."},
    )

    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert client.get("/admin/providers").json() == []


def test_provider_application_validates_indian_phone_and_pin(
    client: TestClient,
    application_payload: dict,
) -> None:
    application_payload["contact_phone"] = "+915987654321"
    response = client.post("/provider-applications", json=application_payload)
    assert response.status_code == 422


def test_provider_applicant_can_only_read_own_application(
    client: TestClient,
    application_payload: dict,
) -> None:
    applicant = AuthPrincipal(
        subject="auth0|provider-one",
        permissions=frozenset({"submit:provider_application"}),
    )
    app.dependency_overrides[get_current_principal] = lambda: applicant
    submitted = client.post("/provider-applications", json=application_payload)
    assert submitted.status_code == 201

    another_provider = AuthPrincipal(
        subject="auth0|provider-two",
        permissions=frozenset({"submit:provider_application"}),
    )
    app.dependency_overrides[get_current_principal] = lambda: another_provider
    assert client.get("/provider-applications/mine").json() == []
    assert client.get("/admin/providers").status_code == 403
    assert (
        client.post(
            f"/admin/provider-applications/{submitted.json()['id']}/approve",
            json={"verification_notes": "This user is not an authorized reviewer."},
        ).status_code
        == 403
    )


def test_provider_cannot_approve_own_application(
    client: TestClient,
    application_payload: dict,
) -> None:
    applicant_and_reviewer = AuthPrincipal(
        subject="auth0|provider-one",
        permissions=frozenset({"submit:provider_application", "manage:providers"}),
    )
    app.dependency_overrides[get_current_principal] = lambda: applicant_and_reviewer
    application = client.post("/provider-applications", json=application_payload).json()

    own_approval = client.post(
        f"/admin/provider-applications/{application['id']}/approve",
        json={"verification_notes": "License checked against the issuing council register."},
    )
    assert own_approval.status_code == 403

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|independent-reviewer",
        permissions=frozenset({"manage:providers"}),
    )
    reviewed_by_another_user = client.post(
        f"/admin/provider-applications/{application['id']}/approve",
        json={"verification_notes": "License checked against the issuing council register."},
    )
    assert reviewed_by_another_user.status_code == 200


def test_evaluation_approval_does_not_mark_application_as_verified(
    client: TestClient,
    application_payload: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="demo-applicant",
        permissions=frozenset({"submit:provider_application"}),
    )
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    clear_settings_cache()

    submitted = client.post("/provider-applications", json=application_payload)
    assert submitted.status_code == 201
    application_id = submitted.json()["id"]

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="demo-reviewer",
        permissions=frozenset({"manage:providers"}),
    )
    approved = client.post(
        f"/admin/provider-applications/{application_id}/approve",
        json={"verification_notes": "Demo-only approval; details not independently verified."},
    )
    assert approved.status_code == 200
    provider = client.get("/admin/providers").json()[0]
    assert provider["verification_status"] == "demo"
    assert provider["verified_at"] is None

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="demo-applicant",
        permissions=frozenset({"submit:provider_application"}),
    )
    application_payload["contact_phone"] = "9876543210"
    application_payload["profile"]["address"]["postal_code"] = "12345"
    response = client.post("/provider-applications", json=application_payload)
    assert response.status_code == 422


def test_approve_allows_blank_optional_note_and_reject_requires_non_whitespace(
    client: TestClient,
    application_payload: dict,
) -> None:
    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="provider-optional-note",
        permissions=frozenset({"submit:provider_application"}),
    )
    submitted = client.post("/provider-applications", json=application_payload)
    assert submitted.status_code == 201
    application_id = submitted.json()["id"]

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="independent-admin-1",
        permissions=frozenset({"manage:providers"}),
    )
    blank_reject = client.post(
        f"/admin/provider-applications/{application_id}/reject",
        json={"reason": "   "},
    )
    assert blank_reject.status_code == 422

    approved = client.post(
        f"/admin/provider-applications/{application_id}/approve",
        json={"verification_notes": ""},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["review_notes"]

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="provider-short-reject",
        permissions=frozenset({"submit:provider_application"}),
    )
    submitted_two = client.post("/provider-applications", json=application_payload)
    assert submitted_two.status_code == 201

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="independent-admin-1",
        permissions=frozenset({"manage:providers"}),
    )
    rejected = client.post(
        f"/admin/provider-applications/{submitted_two.json()['id']}/reject",
        json={"reason": "Invalid ID"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["rejection_reason"] == "Invalid ID"


def test_approve_publishes_immediate_status_fields_and_notifications_stream_accepts_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api import providers as providers_api
    from app.db.tables import UserRecordORM
    from app.security.auth import hash_password

    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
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

    published: list[dict] = []

    def capture_publish(**kwargs):
        published.append(kwargs)
        return 0

    monkeypatch.setattr(providers_api.event_broker, "publish_sync", capture_publish)
    app.dependency_overrides[get_db_session] = override_get_db
    try:
        with session_factory() as db:
            db.add_all(
                [
                    UserRecordORM(
                        auth0_subject="local|notif-prov",
                        email="notifprov@zenkai.care",
                        display_name="Notif Prov",
                        roles_json=["provider_applicant"],
                        password_hash=hash_password("StrongPassword123"),
                        is_active=True,
                    ),
                    UserRecordORM(
                        auth0_subject="local|notif-admin",
                        email="notifadmin@zenkai.care",
                        display_name="Notif Admin",
                        roles_json=["admin"],
                        password_hash=hash_password("StrongPassword123"),
                        is_active=True,
                    ),
                ]
            )
            db.commit()

        with TestClient(app) as c:
            prov_login = c.post(
                "/auth/login",
                json={"email": "notifprov@zenkai.care", "password": "StrongPassword123"},
            )
            assert prov_login.status_code == 200
            prov_token = prov_login.json()["access_token"]

            app_res = c.post(
                "/providers",
                headers={"Authorization": f"Bearer {prov_token}"},
                json={
                    "organization_name": "Fast Sync Care",
                    "contact_name": "Asha Care",
                    "contact_email": "asha@fastsync.in",
                    "contact_phone": "+919822112233",
                    "license_number": "MH-FAST-101",
                    "license_authority": "MNC",
                    "profile": {
                        "provider_type": "home_care",
                        "address": {
                            "street": "Main Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411004",
                        },
                        "service_area_km": 20,
                        "care_levels": ["post_stroke"],
                        "supports": {"mobility": True},
                        "pricing": {"monthly_min": 18000, "monthly_max": 35000},
                        "payment_options": ["monthly"],
                        "languages": ["English", "Hindi"],
                        "amenities": [],
                        "availability": {"status": "accepting_referrals"},
                    },
                },
            )
            assert app_res.status_code == 201
            app_id = app_res.json()["id"]

            admin_login = c.post(
                "/auth/login",
                json={"email": "notifadmin@zenkai.care", "password": "StrongPassword123"},
            )
            assert admin_login.status_code == 200
            admin_token = admin_login.json()["access_token"]

            approved = c.post(
                f"/admin/provider-applications/{app_id}/approve",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={},
            )
            assert approved.status_code == 200
            decided_events = [e for e in published if e["event_type"] == "application_decided"]
            assert len(decided_events) == 1
            assert decided_events[0]["data"]["reviewed_at"]
            assert decided_events[0]["data"]["status"] == "approved"

            # Cookie-only session (no Bearer header) must authenticate /notifications/stream
            with TestClient(app) as cookie_client:
                cookie_client.cookies.set("zenkai_auth_token", prov_token)
                with cookie_client.stream(
                    "GET", "/notifications/stream?max_events=1"
                ) as stream_res:
                    assert stream_res.status_code == 200
                    body = stream_res.read().decode("utf-8")
                    assert "Fast Sync Care" in body
    finally:
        app.dependency_overrides.clear()
        clear_settings_cache()
