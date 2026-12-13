import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import InAppNotificationRecordORM
from app.main import app
from app.security.auth0 import AuthPrincipal, get_current_principal


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    testing_session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    principal = {
        "current": AuthPrincipal(
            subject="auth0|patient-one",
            permissions=frozenset(
                {
                    "create:care_requests",
                    "read:own_care_requests",
                    "withdraw:own_care_requests",
                    "read:notifications",
                }
            ),
            roles=frozenset({"patient"}),
        )
    }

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
    app.dependency_overrides[get_current_principal] = lambda: principal["current"]
    with TestClient(app) as test_client:
        yield test_client, testing_session_factory, principal
    app.dependency_overrides.clear()
    clear_settings_cache()


def test_patient_profile_is_persisted_and_scoped_to_the_signed_in_subject(client) -> None:
    test_client, _session_factory, principal = client
    profile = {
        "display_name": "Asha Patil",
        "phone": "+919876543210",
        "relationship_to_recipient": "daughter",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411038",
    }

    synced = test_client.post(
        "/account/sync",
        json={"email": "asha@example.in", "name": "Asha Patil"},
    )
    assert synced.status_code == 200
    assert synced.json()["roles"] == ["patient"]
    assert test_client.put("/account/patient-profile", json=profile).json() == profile
    assert test_client.get("/account/patient-profile").json() == profile

    principal["current"] = AuthPrincipal(
        subject="auth0|patient-two",
        permissions=frozenset({"read:own_care_requests", "create:care_requests"}),
        roles=frozenset({"patient"}),
    )
    assert test_client.get("/account/patient-profile").json() is None


def test_patient_cannot_access_admin_dashboard(client) -> None:
    test_client, _session_factory, _principal = client

    response = test_client.get("/admin/dashboard")

    assert response.status_code == 403


def test_notifications_are_private_and_can_be_marked_read(client) -> None:
    test_client, session_factory, principal = client
    test_client.post("/account/sync", json={"email": "asha@example.in", "name": "Asha"})

    with session_factory() as db:
        db.add(
            InAppNotificationRecordORM(
                recipient_subject="auth0|patient-one",
                notification_type="provider_response",
                title="Your request was accepted",
                body="A provider responded to your care request.",
                resource_id="referral-1",
            )
        )
        db.add(
            InAppNotificationRecordORM(
                recipient_subject="auth0|patient-two",
                notification_type="provider_response",
                title="Private notification",
                body="This belongs to another account.",
                resource_id="referral-2",
            )
        )
        db.commit()

    response = test_client.get("/notifications")
    assert response.status_code == 200
    assert len(response.json()["items"]) == 1
    notification_id = response.json()["items"][0]["id"]
    assert test_client.patch(f"/notifications/{notification_id}/read").status_code == 200

    principal["current"] = AuthPrincipal(
        subject="auth0|patient-two",
        permissions=frozenset({"read:own_care_requests", "read:notifications"}),
        roles=frozenset({"patient"}),
    )
    assert test_client.patch(f"/notifications/{notification_id}/read").status_code == 404
