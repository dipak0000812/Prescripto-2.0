from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import SessionRecord
from app.main import app


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC-test")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_VERIFY_SERVICE_SID", "VA-test")
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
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
    with TestClient(app) as test_client:
        yield test_client, test_session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def _seed_verified_session(
    test_client: TestClient,
    session_factory: Callable,
) -> str:
    session_id = test_client.post("/sessions").json()["session_id"]
    with session_factory() as db:
        session = db.get(SessionRecord, session_id)
        assert session is not None
        session.phone_verified_at = datetime.now(UTC)
        session.intake.structured_json = {
            "caller": {
                "name": "Asha Patil",
                "phone": "+919876543210",
                "relationship_to_care_recipient": "daughter",
            },
            "care_recipient": {
                "age": 76,
                "current_location": {"city": "Pune", "postal_code": "411038"},
            },
            "care_needs": {"requested_care_types": ["home_care"]},
            "location_preferences": {
                "preferred_city": "Pune",
                "postal_code": "411038",
            },
            "consent": {
                "consent_to_store_information": True,
                "consent_to_contact": True,
                "consent_to_share_with_matched_providers": True,
            },
        }
        db.commit()
    return session_id


def test_phone_verified_family_can_save_resume_and_delete_profile(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, session_factory = client
    monkeypatch.setattr(
        "app.api.family_profiles.send_verification_code",
        lambda phone, *, settings: "pending",
    )
    monkeypatch.setattr(
        "app.api.family_profiles.check_verification_code",
        lambda phone, code, *, settings: code == "123456",
    )
    session_id = _seed_verified_session(test_client, session_factory)

    save = test_client.post(
        f"/sessions/{session_id}/saved-profile",
        json={"save_for_future": True},
    )
    assert save.status_code == 201
    assert save.json()["retention_days"] == 90

    started = test_client.post(
        "/family-profiles/resume/start",
        json={"phone": "9876543210"},
    )
    assert started.status_code == 202
    assert "If an active saved profile exists" in started.json()["message"]

    verified = test_client.post(
        "/family-profiles/resume/verify",
        json={"phone": "+919876543210", "code": "123456"},
    )
    assert verified.status_code == 200
    assert verified.json()["verified"] is True
    profile = verified.json()["profiles"][0]
    assert profile["recipient_age"] == 76
    assert profile["city"] == "Pune"

    resumed = test_client.post(
        "/family-profiles/resume",
        json={
            "profile_id": profile["profile_id"],
            "resume_token": verified.json()["resume_token"],
        },
    )
    assert resumed.status_code == 200
    resumed_id = resumed.json()["session_id"]
    resumed_detail = test_client.get(f"/sessions/{resumed_id}")
    assert resumed_detail.status_code == 200
    assert resumed_detail.json()["contact_verified"] is False
    assert resumed_detail.json()["intake"]["consent"]["consent_to_store_information"] is None


def test_phone_verified_family_can_delete_saved_profile(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, session_factory = client
    monkeypatch.setattr(
        "app.api.family_profiles.send_verification_code",
        lambda phone, *, settings: "pending",
    )
    monkeypatch.setattr(
        "app.api.family_profiles.check_verification_code",
        lambda phone, code, *, settings: True,
    )
    session_id = _seed_verified_session(test_client, session_factory)
    test_client.post(
        f"/sessions/{session_id}/saved-profile",
        json={"save_for_future": True},
    )
    test_client.post(
        "/family-profiles/resume/start",
        json={"phone": "+919876543210"},
    )
    verified = test_client.post(
        "/family-profiles/resume/verify",
        json={"phone": "+919876543210", "code": "123456"},
    )

    deleted = test_client.post(
        "/family-profiles/delete",
        json={"resume_token": verified.json()["resume_token"]},
    )

    assert deleted.status_code == 200
    assert deleted.json()["deleted"] == 1


def test_invalid_profile_resume_codes_count_toward_attempt_limit(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, session_factory = client
    monkeypatch.setattr(
        "app.api.family_profiles.send_verification_code",
        lambda phone, *, settings: "pending",
    )
    monkeypatch.setattr(
        "app.api.family_profiles.check_verification_code",
        lambda phone, code, *, settings: False,
    )
    session_id = _seed_verified_session(test_client, session_factory)
    assert (
        test_client.post(
            f"/sessions/{session_id}/saved-profile",
            json={"save_for_future": True},
        ).status_code
        == 201
    )
    test_client.post(
        "/family-profiles/resume/start",
        json={"phone": "+919876543210"},
    )

    for _ in range(5):
        response = test_client.post(
            "/family-profiles/resume/verify",
            json={"phone": "+919876543210", "code": "000000"},
        )
        assert response.status_code == 200
        assert response.json()["verified"] is False

    blocked = test_client.post(
        "/family-profiles/resume/verify",
        json={"phone": "+919876543210", "code": "000000"},
    )
    assert blocked.status_code == 200
    assert blocked.json()["verified"] is False
