import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import ReferralEventRecordORM, ReferralRecordORM
from app.main import app
from app.security.auth0 import AuthPrincipal, get_current_principal


@pytest.fixture()
def family_request_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.delenv("AUTH0_DOMAIN", raising=False)
    monkeypatch.delenv("AUTH0_AUDIENCE", raising=False)
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = session_factory()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db_session] = override_get_db
    principal = {
        "value": AuthPrincipal(
            subject="auth0|family-a",
            permissions=frozenset({"read:own_care_requests", "withdraw:own_care_requests"}),
        )
    }
    app.dependency_overrides[get_current_principal] = lambda: principal["value"]

    with TestClient(app) as test_client:
        yield test_client, session_factory, principal
    app.dependency_overrides.clear()
    clear_settings_cache()


def _insert_request(session_factory, session_id: str) -> str:
    request_id = "request-family-a"
    with session_factory() as db:
        db.add(
            ReferralRecordORM(
                id=request_id,
                session_id=session_id,
                provider_id="synthetic-provider",
                family_auth0_subject="auth0|family-a",
                status="pending_operator_review",
                validation_snapshot={},
            )
        )
        db.commit()
    return request_id


def test_family_request_access_is_scoped_to_auth0_subject(family_request_client) -> None:
    client, session_factory, principal = family_request_client
    session_id = client.post("/sessions").json()["session_id"]
    request_id = _insert_request(session_factory, session_id)

    own_requests = client.get("/family/requests")
    assert own_requests.status_code == 200
    assert [item["reference_id"] for item in own_requests.json()] == [request_id]
    assert client.get("/admin/referrals").status_code == 403

    principal["value"] = AuthPrincipal(
        subject="auth0|family-b",
        permissions=frozenset({"read:own_care_requests", "withdraw:own_care_requests"}),
    )
    assert client.get("/family/requests").json() == []
    assert client.get(f"/family/requests/{request_id}").status_code == 404
    assert client.post(f"/family/requests/{request_id}/withdraw").status_code == 404


def test_legacy_guest_request_is_not_claimed_by_family_account(family_request_client) -> None:
    client, session_factory, _principal = family_request_client
    own_session_id = client.post("/sessions").json()["session_id"]
    own_request_id = _insert_request(session_factory, own_session_id)
    guest_session_id = client.post("/sessions").json()["session_id"]
    with session_factory() as db:
        db.add(
            ReferralRecordORM(
                id="legacy-guest-request",
                session_id=guest_session_id,
                provider_id="synthetic-provider",
                family_auth0_subject=None,
                status="pending_operator_review",
                validation_snapshot={},
            )
        )
        db.commit()

    requests = client.get("/family/requests")
    assert [item["reference_id"] for item in requests.json()] == [own_request_id]


def test_family_can_withdraw_owned_request_before_provider_handoff(family_request_client) -> None:
    client, session_factory, _principal = family_request_client
    session_id = client.post("/sessions").json()["session_id"]
    request_id = _insert_request(session_factory, session_id)

    response = client.post(f"/family/requests/{request_id}/withdraw")
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    with session_factory() as db:
        event = db.query(ReferralEventRecordORM).filter_by(referral_id=request_id).one()
        assert event.actor_type == "family"
        assert event.actor_id == "auth0|family-a"


def test_family_cannot_withdraw_after_provider_handoff(family_request_client) -> None:
    client, session_factory, _principal = family_request_client
    session_id = client.post("/sessions").json()["session_id"]
    request_id = _insert_request(session_factory, session_id)
    with session_factory() as db:
        referral = db.get(ReferralRecordORM, request_id)
        assert referral is not None
        referral.status = "submitted_to_provider"
        db.commit()

    response = client.post(f"/family/requests/{request_id}/withdraw")
    assert response.status_code == 409


def test_guest_session_does_not_grant_staff_access(family_request_client) -> None:
    client, _session_factory, _principal = family_request_client
    assert client.post("/sessions").status_code == 200
    app.dependency_overrides.pop(get_current_principal)
    assert client.get("/family/requests").status_code == 401
    unauthenticated = client.get("/admin/referrals")
    assert unauthenticated.status_code == 401
    unconfigured = client.get(
        "/admin/referrals",
        headers={"Authorization": "Bearer test-token"},
    )
    assert unconfigured.status_code == 503
