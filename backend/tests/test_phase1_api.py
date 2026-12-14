import asyncio
import json
import secrets
from datetime import UTC, datetime

import httpx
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
    IntakeRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    UserRecordORM,
)
from app.demo.walkthrough import load_demo_script
from app.main import app
from app.security.auth import hash_password
from app.services.events import event_broker
from app.services.rate_limit import request_status_rate_limiter


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    clear_settings_cache()
    request_status_rate_limiter.reset()
    event_broker.reset()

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

    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, session_factory
    app.dependency_overrides.clear()
    request_status_rate_limiter.reset()
    event_broker.reset()
    clear_settings_cache()


def _provider_payload(name: str = "Karve Elder Care", license_no: str = "MH-PN-55001") -> dict:
    return {
        "organization_name": name,
        "contact_name": "Dr. Kavita Rao",
        "contact_email": "kavita@karvecare.in",
        "contact_phone": "+919822112233",
        "website": "https://karvecare.in",
        "license_number": license_no,
        "license_authority": "Maharashtra Nursing Council",
        "profile": {
            "provider_type": "home_care",
            "address": {
                "street": "Karve Nagar",
                "city": "Pune",
                "state": "Maharashtra",
                "postal_code": "411052",
            },
            "service_area_km": 20,
            "care_levels": ["post_stroke", "home_care"],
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
            "pricing": {"monthly_min": 20000, "monthly_max": 35000},
            "payment_options": ["monthly"],
            "languages": ["Marathi", "Hindi", "English"],
            "amenities": ["24x7 supervisor"],
            "availability": {"status": "accepting_referrals"},
        },
    }


def _create_admin(session_factory, email: str = "admin@zenkai.care") -> UserRecordORM:
    with session_factory() as db:
        user = UserRecordORM(
            auth0_subject="local|phase1-admin",
            email=email,
            display_name="Phase 1 Admin",
            roles_json=["admin"],
            password_hash=hash_password("AdminStrongPass123"),
            is_active=True,
        )
        db.add(user)
        db.commit()
        return user


def _login(test_client: TestClient, email: str, password: str) -> str:
    res = test_client.post("/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _signup_provider(test_client: TestClient, email: str, name: str = "Provider User") -> str:
    res = test_client.post(
        "/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123",
            "full_name": name,
            "role": "provider_applicant",
        },
    )
    assert res.status_code == 201
    return res.json()["access_token"]


def test_signup_allows_only_provider_applicant_role(client) -> None:
    test_client, _ = client
    for forbidden_role in ("patient", "admin", "staff", "provider"):
        res = test_client.post(
            "/auth/signup",
            json={
                "email": f"{forbidden_role}@example.in",
                "password": "StrongPassword123",
                "full_name": "Disallowed Role",
                "role": forbidden_role,
            },
        )
        assert res.status_code == 422

    ok = test_client.post(
        "/auth/signup",
        json={
            "email": "applicant@example.in",
            "password": "StrongPassword123",
            "full_name": "Allowed Provider",
            "role": "provider_applicant",
        },
    )
    assert ok.status_code == 201
    assert ok.json()["user"]["roles"] == ["provider_applicant"]


def test_admin_provider_and_tracking_end_to_end_with_audit_and_analytics(client) -> None:
    test_client, session_factory = client

    # Unauthenticated and wrong role permissions strictly enforced
    assert test_client.get("/admin/dashboard").status_code == 401
    assert test_client.get("/admin/analytics").status_code == 401
    assert test_client.get("/events").status_code == 401

    _create_admin(session_factory)
    admin_token = _login(test_client, "admin@zenkai.care", "AdminStrongPass123")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    test_client.cookies.clear()

    prov_token = _signup_provider(test_client, "owner@karvecare.in", "Karve Owner")
    prov_headers = {"Authorization": f"Bearer {prov_token}"}
    test_client.cookies.clear()
    assert test_client.get("/admin/dashboard", headers=prov_headers).status_code == 403
    assert test_client.get("/admin/analytics", headers=prov_headers).status_code == 403
    assert test_client.get("/admin/users", headers=prov_headers).status_code == 403

    # Provider submits application via POST /providers and views via GET /providers/mine
    sub_res = test_client.post("/providers", headers=prov_headers, json=_provider_payload())
    assert sub_res.status_code == 201
    app_id = sub_res.json()["id"]

    mine = test_client.get("/providers/mine", headers=prov_headers)
    assert mine.status_code == 200
    assert len(mine.json()) == 1
    assert mine.json()[0]["status"] == "pending_review"
    assert mine.json()[0]["rejection_reason"] is None

    # Admin filters & inspects application detail
    apps_page = test_client.get(
        "/admin/provider-applications?status=pending_review&q=karve&page=1",
        headers=admin_headers,
    )
    assert apps_page.status_code == 200
    assert apps_page.json()["total"] == 1
    assert apps_page.json()["items"][0]["id"] == app_id

    app_detail = test_client.get(
        f"/admin/provider-applications/{app_id}",
        headers=admin_headers,
    )
    assert app_detail.status_code == 200
    assert app_detail.json()["organization_name"] == "Karve Elder Care"

    # Admin approves application in one transaction
    approved = test_client.post(
        f"/admin/provider-applications/{app_id}/approve",
        headers=admin_headers,
        json={"verification_notes": "Verified MH-PN-55001 license and facility contact details."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    provider_id = approved.json()["provider_id"]
    assert provider_id

    # Re-deciding an already approved application returns 409
    re_approve = test_client.post(
        f"/admin/provider-applications/{app_id}/approve",
        headers=admin_headers,
        json={"verification_notes": "Trying to decide an already decided application."},
    )
    assert re_approve.status_code == 409
    re_reject = test_client.post(
        f"/admin/provider-applications/{app_id}/reject",
        headers=admin_headers,
        json={"reason": "Trying to reject after approval."},
    )
    assert re_reject.status_code == 409

    # Provider profile linked cleanly + role promoted + /providers/mine updated
    mine_after = test_client.get("/providers/mine", headers=prov_headers)
    assert mine_after.json()[0]["status"] == "approved"
    with session_factory() as db:
        provider_row = db.get(ProviderRecordORM, provider_id)
        assert provider_row is not None
        assert provider_row.verification_status == "verified"
        assert provider_row.is_active is True
        assert provider_row.application_id == app_id
        assert provider_row.user_id is not None
        audit_rows = db.query(AuditLogRecordORM).filter_by(target_id=app_id).all()
        assert any(row.action == "approve_application" for row in audit_rows)

    # Patient (NO ACCOUNT!) completes intake and sends direct request -> gets tracking_code
    session_res = test_client.post("/sessions")
    assert session_res.status_code == 200
    session_id = session_res.json()["session_id"]
    for msg in load_demo_script()["user_messages"]:
        r = test_client.post(f"/sessions/{session_id}/messages", json={"content": msg})
        assert r.status_code == 200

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
    tracking_code = confirmed.json()["tracking_code"]
    referral_id = confirmed.json()["reference_id"]
    assert tracking_code.startswith("ZNK-")

    # Other provider cannot read/respond to another provider's referral
    other_token = _signup_provider(test_client, "other@provider.in", "Other Owner")
    other_headers = {"Authorization": f"Bearer {other_token}"}
    test_client.cookies.clear()
    assert test_client.get("/provider/referrals", headers=other_headers).status_code == 403

    # Real provider sees incoming referral & accepts with {decision, note}
    inbox = test_client.get("/provider/referrals", headers=prov_headers)
    assert inbox.status_code == 200
    assert len(inbox.json()) == 1
    assert inbox.json()[0]["tracking_code"] == tracking_code

    responded = test_client.post(
        f"/provider/referrals/{referral_id}/respond",
        headers=prov_headers,
        json={"decision": "accept", "note": "We can start care tomorrow morning in Pune."},
    )
    assert responded.status_code == 200
    assert responded.json()["responded_at"] is not None

    # Public tracking endpoint returns safe status only (no PII)
    tracked = test_client.get(f"/requests/status?code={tracking_code}")
    assert tracked.status_code == 200
    track_data = tracked.json()
    assert track_data["tracking_code"] == tracking_code
    assert track_data["status"] == "accepted"
    assert track_data["provider_name"] == "Karve Elder Care"
    assert track_data["responded_at"] is not None
    assert "98765" not in json.dumps(track_data)
    assert "kavita" not in json.dumps(track_data).lower()

    # Admin dashboard, analytics, referrals filter, users filter
    dash = test_client.get("/admin/dashboard", headers=admin_headers)
    assert dash.status_code == 200
    dash_json = dash.json()
    assert dash_json["applications"]["approved"] == 1
    assert dash_json["new_providers_7d"] >= 1
    assert dash_json["new_referrals_7d"] >= 1
    assert dash_json["acceptance_rate"] == 100.0

    analytics = test_client.get("/admin/analytics?days=7", headers=admin_headers)
    assert analytics.status_code == 200
    an_json = analytics.json()
    assert len(an_json["provider_signups"]) == 7
    assert len(an_json["applications_submitted"]) == 7
    assert len(an_json["referrals_created"]) == 7
    assert len(an_json["referrals_accepted"]) == 7
    assert len(an_json["referrals_rejected"]) == 7
    assert sum(p["count"] for p in an_json["provider_signups"]) == 2
    assert sum(p["count"] for p in an_json["applications_submitted"]) == 1
    assert sum(p["count"] for p in an_json["referrals_created"]) == 1
    assert sum(p["count"] for p in an_json["referrals_accepted"]) == 1

    refs_page = test_client.get(
        f"/admin/referrals?provider_id={provider_id}&page=1",
        headers=admin_headers,
    )
    assert refs_page.status_code == 200
    assert refs_page.json()["total"] == 1

    users_page = test_client.get("/admin/users?page=1", headers=admin_headers)
    assert users_page.status_code == 200
    assert users_page.json()["total"] >= 3


def test_reject_application_writes_audit_log_and_exposes_reason(client) -> None:
    test_client, session_factory = client
    _create_admin(session_factory)
    admin_token = _login(test_client, "admin@zenkai.care", "AdminStrongPass123")
    prov_token = _signup_provider(test_client, "reject@provider.in", "Rejected Care")

    sub = test_client.post(
        "/providers",
        headers={"Authorization": f"Bearer {prov_token}"},
        json=_provider_payload("Rejected Care Org", "MH-BAD-001"),
    )
    assert sub.status_code == 201
    app_id = sub.json()["id"]

    rej = test_client.post(
        f"/admin/provider-applications/{app_id}/reject",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"reason": "Registration number MH-BAD-001 was not found in registry."},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    mine = test_client.get(
        "/providers/mine",
        headers={"Authorization": f"Bearer {prov_token}"},
    )
    assert mine.status_code == 200
    assert mine.json()[0]["rejection_reason"] == (
        "Registration number MH-BAD-001 was not found in registry."
    )

    with session_factory() as db:
        audit_rows = db.query(AuditLogRecordORM).filter_by(target_id=app_id).all()
        assert any(row.action == "reject_application" for row in audit_rows)


def test_tracking_endpoint_404_and_rate_limits(client) -> None:
    test_client, _ = client
    assert test_client.get("/requests/status?code=ZNK-MISSING1").status_code == 404

    for _ in range(30):
        res = test_client.get("/requests/status?code=ZNK-MISSING1")
        if res.status_code == 429:
            break
    else:
        pytest.fail("Expected GET /requests/status to rate-limit excessive requests with 429")


def test_sse_events_pub_sub_scopes_by_role_and_user() -> None:
    event_broker.reset()
    admin_sub = event_broker.subscribe(
        subject="local|admin",
        roles={"admin"},
        permissions={"view:admin_dashboard"},
    )
    prov1_sub = event_broker.subscribe(
        subject="local|prov-1",
        roles={"provider_applicant"},
        permissions=set(),
    )
    prov2_sub = event_broker.subscribe(
        subject="local|prov-2",
        roles={"provider_applicant"},
        permissions=set(),
    )

    event_broker.publish_sync(
        event_type="application_submitted",
        data={"application_id": "app-1"},
        roles={"admin", "staff"},
    )
    event_broker.publish_sync(
        event_type="application_decided",
        data={"application_id": "app-1", "status": "approved"},
        user_ids={"local|prov-1"},
        roles={"admin"},
    )

    assert len(admin_sub.drain_nowait()) == 2
    assert len(prov1_sub.drain_nowait()) == 1
    assert len(prov2_sub.drain_nowait()) == 0


async def test_sse_events_http_endpoint_streams_role_scoped_events(client) -> None:
    test_client, session_factory = client
    _create_admin(session_factory)
    admin_token = _login(test_client, "admin@zenkai.care", "AdminStrongPass123")
    test_client.cookies.clear()

    async def _publish_soon() -> None:
        await asyncio.sleep(0.05)
        event_broker.publish_sync(
            event_type="application_submitted",
            data={"application_id": "app-live-1"},
            roles={"admin", "staff"},
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as async_client:
        unauth = await async_client.get("/events")
        assert unauth.status_code == 401

        publisher = asyncio.create_task(_publish_soon())
        async with async_client.stream(
            "GET",
            "/events?heartbeat_seconds=0.5&max_events=1",
            headers={"Authorization": f"Bearer {admin_token}"},
        ) as stream:
            assert stream.status_code == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            body = (await stream.aread()).decode("utf-8")
        await publisher
        assert ": connected" in body
        assert "event: application_submitted" in body
        assert "app-live-1" in body


def test_admin_dashboard_accepts_days_query_param_and_referrals_list_consented(client) -> None:
    test_client, session_factory = client
    _create_admin(session_factory)
    admin_token = _login(test_client, "admin@zenkai.care", "AdminStrongPass123")
    headers = {"Authorization": f"Bearer {admin_token}"}

    for valid_days in (7, 30, 90):
        resp = test_client.get(f"/admin/dashboard?days={valid_days}", headers=headers)
        assert resp.status_code == 200
        assert len(resp.json()["signups_by_day"]) == valid_days

    invalid = test_client.get("/admin/dashboard?days=15", headers=headers)
    assert invalid.status_code == 422

    # Consented referral without SMS verification (local dev flow) should still list in admin queue
    prov_token = _signup_provider(test_client, "localref@provider.in", "Local Ref Org")
    sub = test_client.post(
        "/providers",
        headers={"Authorization": f"Bearer {prov_token}"},
        json=_provider_payload("Local Ref Org", "MH-REF-900"),
    )
    app_id = sub.json()["id"]
    approved = test_client.post(
        f"/admin/provider-applications/{app_id}/approve",
        headers=headers,
        json={"verification_notes": "Verified against official state nursing registry records."},
    )
    assert approved.status_code == 200
    provider_id = approved.json()["provider_id"]
    sess = test_client.post("/sessions").json()["session_id"]
    with session_factory() as db:
        intake = db.query(IntakeRecordORM).filter_by(session_id=sess).one()
        intake.structured_json = {
            "caller": {
                "name": "Sunita Rao",
                "phone": "+919811223344",
                "relationship_to_care_recipient": "Child",
            },
            "care_recipient": {"age": 80},
            "location_preferences": {"preferred_city": "Pune", "postal_code": "411004"},
            "care_needs": {"requested_care_types": ["home_care"]},
            "consent": {"consent_to_share_with_provider": True},
        }
        db.add(
            ReferralRecordORM(
                session_id=sess,
                provider_id=provider_id,
                tracking_code="ZNK-LOCAL900",
                status="pending_provider_response",
                share_consent_at=datetime.now(UTC),
                contact_verified_at=None,
            )
        )
        db.commit()

    refs = test_client.get("/admin/referrals?page=1", headers=headers)
    assert refs.status_code == 200
    assert refs.json()["total"] == 1
    assert refs.json()["items"][0]["tracking_code"] == "ZNK-LOCAL900"
