from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import (
    MatchRecordORM,
    NotificationOutboxRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    SessionRecord,
    UserRecordORM,
)
from app.main import app
from app.models.intake import IntakeRecord
from app.models.match import MatchResult
from app.models.provider import ProviderRecord
from app.security.auth0 import (
    AuthPrincipal,
    get_current_principal,
    get_family_request_principal,
)
from app.services.conversation import _populate_provider_matches


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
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
    app.dependency_overrides[get_family_request_principal] = lambda: AuthPrincipal(
        subject="auth0|family-test",
        permissions=frozenset({"create:care_requests"}),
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
        availability={"status": "accepting_referrals"},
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
            ProviderApplicationRecordORM(
                auth0_subject="auth0|provider-test",
                organization_name=provider.name,
                contact_name="Provider Demo",
                contact_email="provider@example.in",
                contact_phone="+912012345678",
                license_number="SYNTHETIC-123",
                license_authority="Synthetic test authority",
                profile_json={
                    "provider_type": "home_care",
                    "address": {
                        "city": "Pune",
                        "state": "Maharashtra",
                        "postal_code": "411038",
                    },
                    "pricing": {"monthly_min": 18000, "monthly_max": 50000},
                    "languages": ["Marathi", "Hindi", "English"],
                    "availability": {"status": "accepting_referrals"},
                },
                status="approved",
                provider_id=provider.id,
            )
        )
        other_provider = provider.model_copy(
            update={"id": "other-verified-provider", "name": "Other Home Care"}
        )
        db.add(
            ProviderRecordORM(
                id=other_provider.id,
                name=other_provider.name,
                provider_type=other_provider.provider_type,
                payload_json=other_provider.model_dump(mode="json"),
                verification_status="verified",
                is_active=True,
                contact_json={"phone": "+912012345679"},
            )
        )
        db.add(
            ProviderApplicationRecordORM(
                auth0_subject="auth0|other-provider",
                organization_name=other_provider.name,
                contact_name="Other Provider",
                contact_email="other-provider@example.in",
                contact_phone="+912012345679",
                license_number="SYNTHETIC-456",
                license_authority="Synthetic test authority",
                profile_json={
                    "provider_type": "home_care",
                    "address": {
                        "city": "Pune",
                        "state": "Maharashtra",
                        "postal_code": "411038",
                    },
                    "pricing": {"monthly_min": 18000, "monthly_max": 50000},
                    "languages": ["Marathi"],
                    "availability": {"status": "accepting_referrals"},
                },
                status="approved",
                provider_id=other_provider.id,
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


def test_provider_match_includes_email_only_for_verified_provider(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, session_factory = client
    session_id = test_client.post("/sessions").json()["session_id"]
    _insert_verified_match(session_factory, session_id)
    monkeypatch.setattr(
        "app.services.conversation.match_providers",
        lambda *_args, **_kwargs: [
            MatchResult(
                provider_id="verified-provider",
                provider_name="Sahyadri Home Nursing",
                provider_type="home_care",
                city="Pune",
                state="Maharashtra",
                postal_code="411038",
                monthly_min=18000,
                monthly_max=50000,
                languages=["Marathi", "Hindi", "English"],
                score=0.9,
                rank=1,
            ),
            MatchResult(
                provider_id="other-verified-provider",
                provider_name="Other Home Care",
                provider_type="home_care",
                city="Pune",
                state="Maharashtra",
                postal_code="411038",
                monthly_min=18000,
                monthly_max=50000,
                languages=["Marathi"],
                score=0.8,
                rank=2,
            ),
        ],
    )

    with session_factory() as db:
        session = db.get(SessionRecord, session_id)
        assert session is not None
        intake = IntakeRecord.model_validate(session.intake.structured_json)
        matches, _ = _populate_provider_matches(db, session_id, intake)

    contacts = {match["provider_id"]: match["contact_email"] for match in matches}
    assert contacts["verified-provider"] == "care@example.in"
    assert contacts["other-verified-provider"] is None


def test_legacy_direct_submission_endpoint_cannot_create_real_demo_referrals(
    client,
) -> None:
    test_client, _session_factory = client
    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|family-test",
        permissions=frozenset({"read:own_care_requests"}),
    )

    response = test_client.post(
        "/family/requests/submit-to-provider",
        json={
            "provider_id": "verified-provider",
            "share_consent": True,
            "contact_verified": True,
        },
    )

    assert response.status_code == 409
    assert "unavailable in demo and development modes" in response.json()["detail"]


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
    with session_factory() as db:
        referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one()
        assert referral.family_auth0_subject == "auth0|family-test"
        assert submitted.json()["reference_id"] == referral.id
    session_detail = test_client.get(f"/sessions/{session_id}")
    assert session_detail.json()["referral"]["reference_id"] == submitted.json()["reference_id"]

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|family-test",
        permissions=frozenset({"read:own_care_requests"}),
    )
    family_cannot_open_admin_queue = test_client.get("/admin/referrals")
    assert family_cannot_open_admin_queue.status_code == 403

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="staff-test",
        permissions=frozenset({"manage:referrals", "manage:providers", "read:operator"}),
    )
    queue = test_client.get("/admin/referrals")
    assert queue.status_code == 200
    item = queue.json()[0]
    assert item["family"]["phone"] == "+919876543210"
    assert item["provider"]["name"] == "Sahyadri Home Nursing"
    assert item["care_summary"]["postal_code"] == "411038"

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|family-test",
        permissions=frozenset({"read:own_care_requests"}),
    )
    family_requests = test_client.get("/family/requests")
    assert family_requests.status_code == 200
    assert family_requests.json()[0]["reference_id"] == item["referral_id"]

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="staff-test",
        permissions=frozenset({"manage:referrals", "manage:providers", "read:operator"}),
    )
    assignable = test_client.get("/admin/referrals/providers")
    assert assignable.status_code == 200
    assert {row["id"] for row in assignable.json()} == {
        "verified-provider",
        "other-verified-provider",
    }

    unapproved_assignment = test_client.post(
        f"/admin/referrals/{item['referral_id']}/assign",
        json={
            "provider_id": "unapproved-provider",
            "notes": "Attempting an assignment to an unapproved provider.",
        },
    )
    assert unapproved_assignment.status_code == 422

    assigned = test_client.post(
        f"/admin/referrals/{item['referral_id']}/assign",
        json={
            "provider_id": "verified-provider",
            "notes": "Assigned after reviewing fit, availability, and family preferences.",
        },
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "provider_assigned"

    sent_to_provider = test_client.post(
        f"/admin/referrals/{item['referral_id']}/send",
        json={"notes": "Referral available in the provider's secure Zenkai inbox."},
    )
    assert sent_to_provider.status_code == 200
    assert sent_to_provider.json()["status"] == "submitted_to_provider"
    duplicate_send = test_client.post(
        f"/admin/referrals/{item['referral_id']}/send",
        json={"notes": "Attempting to send the same referral a second time."},
    )
    assert duplicate_send.status_code == 409

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|provider-test",
        permissions=frozenset({"read:provider_referrals", "respond:provider_referrals"}),
    )
    provider_inbox = test_client.get("/provider/referrals")
    assert provider_inbox.status_code == 200
    assert provider_inbox.json()[0]["referral_id"] == item["referral_id"]
    assert provider_inbox.json()[0]["family"]["phone"] == "+919876543210"

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|other-provider",
        permissions=frozenset({"read:provider_referrals"}),
    )
    other_provider_inbox = test_client.get("/provider/referrals")
    assert other_provider_inbox.status_code == 200
    assert other_provider_inbox.json() == []
    other_provider_referral = test_client.get(f"/provider/referrals/{item['referral_id']}")
    assert other_provider_referral.status_code == 404

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|other-provider",
        permissions=frozenset(),
    )
    no_provider_permission = test_client.get("/provider/referrals")
    assert no_provider_permission.status_code == 403

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|provider-test",
        permissions=frozenset({"read:provider_referrals", "respond:provider_referrals"}),
    )
    provider_response = test_client.post(
        f"/provider/referrals/{item['referral_id']}/respond",
        json={
            "status": "provider_accepted",
            "response": "We can support this family's requested care preferences.",
        },
    )
    assert provider_response.status_code == 200
    assert provider_response.json()["status"] == "provider_accepted"
    duplicate_response = test_client.post(
        f"/provider/referrals/{item['referral_id']}/respond",
        json={
            "status": "provider_declined",
            "response": "This referral has already been accepted.",
        },
    )
    assert duplicate_response.status_code == 409

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|family-test",
        permissions=frozenset({"read:own_care_requests", "withdraw:own_care_requests"}),
    )
    family_status = test_client.get("/family/requests")
    assert family_status.status_code == 200
    assert family_status.json()[0]["status"] == "provider_accepted"
    cannot_withdraw_after_handoff = test_client.post(
        f"/family/requests/{item['referral_id']}/withdraw"
    )
    assert cannot_withdraw_after_handoff.status_code == 409

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="staff-test",
        permissions=frozenset({"manage:referrals", "manage:providers", "read:operator"}),
    )
    contacted = test_client.post(
        f"/admin/referrals/{item['referral_id']}/status",
        json={
            "status": "contacted_provider",
            "notes": "Called the provider and confirmed the service area.",
        },
    )
    assert contacted.status_code == 409
    events = test_client.get(f"/admin/referrals/{item['referral_id']}/events")
    assert [event["to_status"] for event in events.json()] == [
        "pending_operator_review",
        "provider_assigned",
        "submitted_to_provider",
        "provider_accepted",
    ]


@pytest.mark.parametrize("deployment_mode", ["production", "staging"])
def test_patient_can_submit_a_consent_verified_referral_directly_to_provider(
    client,
    monkeypatch: pytest.MonkeyPatch,
    deployment_mode: str,
) -> None:
    test_client, session_factory = client
    session_id = test_client.post("/sessions").json()["session_id"]
    _insert_verified_match(session_factory, session_id)
    with session_factory() as db:
        db.add(
            UserRecordORM(
                auth0_subject="auth0|family-test",
                email="account-family@example.in",
                roles_json=["patient"],
            )
        )
        db.commit()

    monkeypatch.setenv("APP_ENV", deployment_mode)
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", deployment_mode)
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("ENABLE_EMAIL_NOTIFICATIONS", "true")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setenv("EMAIL_FROM_ADDRESS", "Zenkai <care@example.in>")
    monkeypatch.setenv("STAFF_NOTIFICATION_EMAIL", "staff@example.in")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC_TEST_ACCOUNT_SID")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_VERIFY_SERVICE_SID", "VA_TEST_VERIFY_SERVICE_SID")
    clear_settings_cache()

    class TwilioResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, str]:
            return {"status": "approved"}

    monkeypatch.setattr(
        "app.services.contact_verification.httpx.post",
        lambda *_args, **_kwargs: TwilioResponse(),
    )
    assert (
        test_client.post(
            f"/sessions/{session_id}/select-provider",
            json={"provider_id": "verified-provider"},
        ).status_code
        == 200
    )
    assert test_client.post(f"/sessions/{session_id}/contact-verification/start").status_code == 200
    assert (
        test_client.post(
            f"/sessions/{session_id}/contact-verification/check",
            json={"code": "123456"},
        ).json()["verified"]
        is True
    )

    submitted = test_client.post(
        f"/sessions/{session_id}/confirm-referral",
        json={"share_consent": True, "send_directly": True},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_provider_response"

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|provider-test",
        permissions=frozenset(
            {
                "read:provider_referrals",
                "respond:provider_referrals",
                "read:notifications",
            }
        ),
    )
    provider_inbox = test_client.get("/provider/referrals")
    assert provider_inbox.status_code == 200
    assert provider_inbox.json()[0]["referral_id"] == submitted.json()["reference_id"]
    provider_notifications = test_client.get("/notifications")
    assert provider_notifications.json()["unread_count"] == 1

    accepted = test_client.post(
        f"/provider/referrals/{submitted.json()['reference_id']}/respond",
        json={
            "status": "provider_accepted",
            "response": "We can support this family's requested care preferences.",
        },
    )
    assert accepted.status_code == 200

    app.dependency_overrides[get_current_principal] = lambda: AuthPrincipal(
        subject="auth0|family-test",
        permissions=frozenset({"read:own_care_requests", "read:notifications"}),
    )
    family_requests = test_client.get("/family/requests")
    assert family_requests.json()[0]["status"] == "provider_accepted"
    family_notifications = test_client.get("/notifications")
    assert family_notifications.json()["unread_count"] == 1
    with session_factory() as db:
        recipients = {
            notification.recipient for notification in db.query(NotificationOutboxRecordORM).all()
        }
    assert recipients == {"care@example.in", "account-family@example.in"}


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

    blocked_verification = test_client.post(f"/sessions/{session_id}/contact-verification/start")
    assert blocked_verification.status_code == 403

    submitted = test_client.post(
        f"/sessions/{session_id}/confirm-referral",
        json={"share_consent": True},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "mock_complete"
    assert submitted.json()["reference_id"]
    with session_factory() as db:
        referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one()
        assert referral.family_auth0_subject is None


def test_local_guest_confirmation_is_real_when_not_in_demo_mode(client) -> None:
    test_client, session_factory = client
    app.dependency_overrides.pop(get_family_request_principal)
    session_id = test_client.post("/sessions").json()["session_id"]
    _insert_verified_match(session_factory, session_id)

    selected = test_client.post(
        f"/sessions/{session_id}/select-provider",
        json={"provider_id": "verified-provider"},
    )
    assert selected.status_code == 200
    submitted = test_client.post(
        f"/sessions/{session_id}/confirm-referral",
        json={"share_consent": True},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_operator_review"
    assert submitted.json()["tracking_code"]
    with session_factory() as db:
        referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one()
        assert referral.family_auth0_subject is None
        assert referral.tracking_code == submitted.json()["tracking_code"]


def test_live_deployment_mode_submits_real_referral_without_twilio_and_exposes_session_flag(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, session_factory = client
    session_id = test_client.post("/sessions").json()["session_id"]
    _insert_verified_match(session_factory, session_id)

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "live")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("TWILIO_VERIFY_SERVICE_SID", raising=False)
    clear_settings_cache()

    detail = test_client.get(f"/sessions/{session_id}")
    assert detail.status_code == 200
    assert detail.json()["requires_phone_verification"] is False

    selected = test_client.post(
        f"/sessions/{session_id}/select-provider",
        json={"provider_id": "verified-provider"},
    )
    assert selected.status_code == 200

    submitted = test_client.post(
        f"/sessions/{session_id}/confirm-referral",
        json={"share_consent": True, "send_directly": True},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_provider_response"
    assert submitted.json()["tracking_code"]
