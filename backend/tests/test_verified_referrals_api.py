from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import MatchRecordORM, ProviderRecordORM, SessionRecord
from app.main import app
from app.models.provider import ProviderRecord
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
        subject="staff-test",
        permissions=frozenset({"manage:referrals", "manage:providers", "read:operator"}),
    )
    with TestClient(app) as test_client:
        yield test_client, testing_session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def _insert_verified_match(session_factory: Callable, session_id: str) -> None:
    provider = ProviderRecord(
        id="verified-provider",
        name="Sahyadri Home Nursing",
        provider_type="home_care",
        address={
            "street": "Kothrud",
            "city": "Pune",
            "state": "Maharashtra",
            "postal_code": "411038",
        },
        pricing={"monthly_min": 18000, "monthly_max": 50000},
        languages=["Marathi", "Hindi", "English"],
        quality={"license_status": "manually_verified"},
    )
    with session_factory() as db:
        session = db.get(SessionRecord, session_id)
        assert session is not None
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
            "care_needs": {
                "requested_care_types": ["home_care"],
                "conditions_relevant_to_care": ["post-stroke recovery"],
            },
            "timing": {"urgency": "within one week"},
            "location_preferences": {
                "preferred_city": "Pune",
                "postal_code": "411038",
            },
            "financial": {"monthly_budget_max": 35000},
            "preferences": {"language_preferences": ["Marathi"]},
            "consent": {
                "consent_to_store_information": True,
                "consent_to_contact": True,
                "consent_to_share_with_matched_providers": False,
            },
        }
        db.add(
            ProviderRecordORM(
                id=provider.id,
                name=provider.name,
                provider_type=provider.provider_type,
                payload_json=provider.model_dump(mode="json"),
                verification_status="verified",
                is_active=True,
                contact_json={
                    "phone": "+912012345678",
                    "email": "care@example.in",
                },
            )
        )
        db.add(
            MatchRecordORM(
                session_id=session_id,
                provider_id=provider.id,
                score=0.9,
                rank=1,
                explanation_json={"provider_id": provider.id},
            )
        )
        db.commit()


def test_production_referral_requires_verified_phone_and_records_staff_handoff(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, session_factory = client
    session_id = test_client.post("/sessions").json()["session_id"]
    _insert_verified_match(session_factory, session_id)

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC_TEST_ACCOUNT_SID")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_VERIFY_SERVICE_SID", "VA_TEST_VERIFY_SERVICE_SID")
    clear_settings_cache()

    class TwilioResponse:
        def __init__(self, status: str):
            self.status = status

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, str]:
            return {"status": self.status}

    def mock_twilio_post(url: str, **_kwargs) -> TwilioResponse:
        return TwilioResponse("approved" if url.endswith("/VerificationCheck") else "pending")

    monkeypatch.setattr("app.services.contact_verification.httpx.post", mock_twilio_post)

    selected = test_client.post(
        f"/sessions/{session_id}/select-provider",
        json={"provider_id": "verified-provider"},
    )
    assert selected.status_code == 200
    assert selected.json()["status"] == "awaiting_confirmation"

    confirmation_url = f"/sessions/{session_id}/confirm-referral"
    unverified = test_client.post(confirmation_url, json={"share_consent": True})
    assert unverified.status_code == 400
    assert "Verify the contact phone" in unverified.json()["detail"]

    sent = test_client.post(f"/sessions/{session_id}/contact-verification/start")
    assert sent.status_code == 200
    assert sent.json()["masked_phone"] == "******3210"
    verified = test_client.post(
        f"/sessions/{session_id}/contact-verification/check",
        json={"code": "123456"},
    )
    assert verified.status_code == 200
    assert verified.json()["verified"] is True

    submitted = test_client.post(confirmation_url, json={"share_consent": True})
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_operator_review"

    queue = test_client.get("/admin/referrals")
    assert queue.status_code == 200
    item = queue.json()[0]
    assert item["family"]["phone"] == "+919876543210"
    assert item["provider"]["name"] == "Sahyadri Home Nursing"
    assert item["care_summary"]["postal_code"] == "411038"

    contacted = test_client.post(
        f"/admin/referrals/{item['referral_id']}/status",
        json={
            "status": "contacted_provider",
            "notes": "Called the provider and confirmed the service area.",
        },
    )
    assert contacted.status_code == 200
    handed_off = test_client.post(
        f"/admin/referrals/{item['referral_id']}/status",
        json={
            "status": "submitted_to_provider",
            "notes": "Shared the consented care summary with the provider.",
        },
    )
    assert handed_off.status_code == 200
    events = test_client.get(f"/admin/referrals/{item['referral_id']}/events")
    assert [event["to_status"] for event in events.json()] == [
        "pending_operator_review",
        "contacted_provider",
        "submitted_to_provider",
    ]


def test_evaluation_demo_allows_demo_listing_and_records_mock_referral(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, session_factory = client
    session_id = test_client.post("/sessions").json()["session_id"]
    _insert_verified_match(session_factory, session_id)
    with session_factory() as db:
        provider = db.get(ProviderRecordORM, "verified-provider")
        assert provider is not None
        provider.verification_status = "demo"
        db.commit()

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "true")
    clear_settings_cache()

    selected = test_client.post(
        f"/sessions/{session_id}/select-provider",
        json={"provider_id": "verified-provider"},
    )
    assert selected.status_code == 200
    assert selected.json()["status"] == "awaiting_confirmation"

    blocked_verification = test_client.post(
        f"/sessions/{session_id}/contact-verification/start"
    )
    assert blocked_verification.status_code == 403

    submitted = test_client.post(
        f"/sessions/{session_id}/confirm-referral",
        json={"share_consent": True},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "mock_complete"
