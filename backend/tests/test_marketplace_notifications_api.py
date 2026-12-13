import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import NotificationOutboxRecordORM
from app.main import app
from app.security.auth0 import AuthPrincipal, get_current_principal


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ENABLE_EMAIL_NOTIFICATIONS", "true")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("EMAIL_FROM_ADDRESS", "Zenkai <care@example.org>")
    monkeypatch.setenv("STAFF_NOTIFICATION_EMAIL", "staff@example.org")
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        session = test_session_factory()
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
        subject="marketplace-test",
        permissions=frozenset(
            {"submit:provider_application", "manage:providers", "manage:referrals"}
        ),
    )
    with TestClient(app) as test_client:
        yield test_client, test_session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def _application_payload() -> dict:
    return {
        "organization_name": "Sahyadri Home Nursing",
        "contact_name": "Ananya Deshmukh",
        "contact_email": "care@example.in",
        "contact_phone": "9876543210",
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
            "pricing": {"monthly_min": 18000, "monthly_max": 50000},
            "languages": ["Marathi", "Hindi", "English"],
        },
    }


def test_provider_onboarding_queues_applicant_and_staff_email(
    client,
) -> None:
    test_client, session_factory = client

    submitted = test_client.post("/provider-applications", json=_application_payload())

    assert submitted.status_code == 201
    with session_factory() as db:
        notifications = db.query(NotificationOutboxRecordORM).all()
        assert len(notifications) == 2
        assert {item.recipient for item in notifications} == {
            "care@example.in",
            "staff@example.org",
        }
        assert all(item.status == "pending" for item in notifications)

    access = test_client.get("/admin/access")
    assert access.status_code == 200
    assert access.json()["permissions"] == [
        "manage:providers",
        "manage:referrals",
        "submit:provider_application",
    ]


def test_review_decision_queues_provider_status_email(client) -> None:
    test_client, session_factory = client
    submitted = test_client.post("/provider-applications", json=_application_payload())
    application_id = submitted.json()["id"]

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="marketplace-reviewer",
        permissions=frozenset({"manage:providers"}),
    )
    approved = test_client.post(
        f"/admin/provider-applications/{application_id}/approve",
        json={"verification_notes": "License checked against the issuing council register."},
    )

    assert approved.status_code == 200
    with session_factory() as db:
        notifications = db.query(NotificationOutboxRecordORM).all()
        assert len(notifications) == 3
        decision_email = next(
            item for item in notifications if item.subject == "Zenkai provider application approved"
        )
        assert decision_email.recipient == "care@example.in"
        assert "verified listing" in decision_email.text_body


def test_provider_reviewer_cannot_read_referral_queue(client) -> None:
    test_client, _ = client
    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="provider-reviewer",
        permissions=frozenset({"manage:providers"}),
    )

    access = test_client.get("/admin/access")
    provider_listings = test_client.get("/admin/providers")
    referral_queue = test_client.get("/admin/referrals")

    assert access.json()["permissions"] == ["manage:providers"]
    assert provider_listings.status_code == 200
    assert referral_queue.status_code == 403
