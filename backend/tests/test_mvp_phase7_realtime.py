import secrets
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.events import DEFAULT_HEARTBEAT_SECONDS
from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import (
    InAppNotificationRecordORM,
    NotificationOutboxRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    UserRecordORM,
)
from app.main import app
from app.security.auth import hash_password
from app.services.events import event_broker


def _seed_phase7_data(session_factory) -> None:
    with session_factory() as db:
        db.add_all(
            [
                UserRecordORM(
                    auth0_subject="local|admin-p7",
                    email="admin.p7@zenkai.care",
                    display_name="Admin P7",
                    roles_json=["admin"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov1-p7",
                    email="prov1.p7@zenkai.care",
                    display_name="Provider One P7",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov2-p7",
                    email="prov2.p7@zenkai.care",
                    display_name="Provider Two P7",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
            ]
        )
        for pid, sub, name, lic in (
            ("prov-p7-1", "local|prov1-p7", "Realtime One Care", "MH-P7-001"),
            ("prov-p7-2", "local|prov2-p7", "Realtime Two Care", "MH-P7-002"),
        ):
            db.add(
                ProviderRecordORM(
                    id=pid,
                    name=name,
                    provider_type="home_care",
                    verification_status="verified",
                    is_active=True,
                    user_id=sub,
                    capacity=1,
                    contact_json={"email": f"{pid}@example.in", "phone": "+919822001122"},
                    payload_json={
                        "id": pid,
                        "name": name,
                        "provider_type": "home_care",
                        "address": {
                            "street": "FC Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411004",
                        },
                        "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                        "languages": ["English", "Marathi"],
                        "availability": {"status": "accepting_referrals"},
                    },
                )
            )
            db.add(
                ProviderApplicationRecordORM(
                    auth0_subject=sub,
                    organization_name=name,
                    contact_name="Director",
                    contact_email=f"{pid}@example.in",
                    contact_phone="+919822001122",
                    license_number=lic,
                    license_authority="MNC",
                    profile_json={
                        "provider_type": "home_care",
                        "address": {
                            "street": "FC Rd",
                            "city": "Pune",
                            "state": "Maharashtra",
                            "postal_code": "411004",
                        },
                        "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                        "languages": ["English", "Marathi"],
                    },
                    status="approved",
                    provider_id=pid,
                )
            )
        db.commit()


def _build_phase7_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    enable_email: bool = False,
):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "false")
    monkeypatch.setenv("ENABLE_AVAILABILITY_CHECKS", "true")
    monkeypatch.setenv("ENABLE_EMAIL_NOTIFICATIONS", "true" if enable_email else "false")
    if enable_email:
        monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
        monkeypatch.setenv("EMAIL_FROM_ADDRESS", "Zenkai <notifications@zenkai.care>")
        monkeypatch.setenv("STAFF_NOTIFICATION_EMAIL", "ops@zenkai.care")
    clear_settings_cache()
    event_broker.reset()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    _seed_phase7_data(session_factory)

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
    return TestClient(app), session_factory


@pytest.fixture()
def phase7_client(monkeypatch: pytest.MonkeyPatch):
    test_client, session_factory = _build_phase7_client(monkeypatch, enable_email=False)
    with test_client:
        yield test_client, session_factory
    event_broker.reset()
    app.dependency_overrides.clear()
    clear_settings_cache()


@pytest.fixture()
def phase7_email_client(monkeypatch: pytest.MonkeyPatch):
    test_client, session_factory = _build_phase7_client(monkeypatch, enable_email=True)
    with test_client:
        yield test_client, session_factory
    event_broker.reset()
    app.dependency_overrides.clear()
    clear_settings_cache()


def _signup_patient(client: TestClient, *, email: str, name: str) -> tuple[str, str]:
    res = client.post(
        "/auth/patient/signup",
        json={"email": email, "password": "StrongPassword123!", "full_name": name},
    )
    assert res.status_code == 201
    data = res.json()
    return data["access_token"], data["user"]["subject"]


def test_sse_events_role_scoping_across_full_request_lifecycle(phase7_client) -> None:
    test_client, session_factory = phase7_client
    assert DEFAULT_HEARTBEAT_SECONDS == 20.0

    p1_tok, p1_sub = _signup_patient(test_client, email="p1.rt@example.in", name="Patient One")
    p2_tok, p2_sub = _signup_patient(test_client, email="p2.rt@example.in", name="Patient Two")
    admin_tok = test_client.post(
        "/auth/login",
        json={"email": "admin.p7@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov1_tok = test_client.post(
        "/auth/login",
        json={"email": "prov1.p7@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    admin_stream = event_broker.subscribe(
        subject="local|admin-p7",
        roles={"admin"},
        permissions={"view:admin_dashboard", "read:notifications"},
    )
    p1_stream = event_broker.subscribe(
        subject=p1_sub,
        roles={"patient"},
        permissions={"create:care_requests", "read:own_care_requests", "read:notifications"},
    )
    p2_stream = event_broker.subscribe(
        subject=p2_sub,
        roles={"patient"},
        permissions={"create:care_requests", "read:own_care_requests", "read:notifications"},
    )
    prov1_stream = event_broker.subscribe(
        subject="local|prov1-p7",
        roles={"provider"},
        permissions={"read:provider_referrals", "respond:provider_referrals", "read:notifications"},
    )
    prov2_stream = event_broker.subscribe(
        subject="local|prov2-p7",
        roles={"provider"},
        permissions={"read:provider_referrals", "respond:provider_referrals", "read:notifications"},
    )

    start = date.today() + timedelta(days=10)
    end = start + timedelta(days=3)

    # 1. Patient 1 creates request -> admins receive request_created + notification; others do not
    created = test_client.post(
        "/requests",
        headers={"Authorization": f"Bearer {p1_tok}"},
        json={
            "provider_id": "prov-p7-1",
            "care_start_date": start.isoformat(),
            "care_end_date": end.isoformat(),
            "care_summary": "Live event care verification request.",
            "consent_to_share": True,
            "patient_name": "Patient One",
            "patient_phone": "9822001122",
            "patient_email": "p1.rt@example.in",
        },
    )
    assert created.status_code == 201
    req1 = created.json()

    admin_events = admin_stream.drain_nowait()
    assert any(ev["type"] == "request_created" for ev in admin_events)
    assert any(ev["type"] == "notification" for ev in admin_events)
    assert [ev for ev in p2_stream.drain_nowait()] == []
    assert [ev for ev in prov1_stream.drain_nowait()] == []
    assert [ev for ev in prov2_stream.drain_nowait()] == []
    p1_stream.drain_nowait()

    # 2. Admin approves -> admin, patient_1 AND prov1 notified; patient_2 & prov2 isolated
    approved = test_client.post(
        f"/admin/requests/{req1['id']}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Verified and approved."},
    )
    assert approved.status_code == 200

    assert any(ev["type"] == "request_admin_decided" for ev in admin_stream.drain_nowait())
    p1_decided = p1_stream.drain_nowait()
    assert any(ev["type"] == "request_admin_decided" for ev in p1_decided)
    assert any(ev["type"] == "notification" for ev in p1_decided)

    prov1_decided = prov1_stream.drain_nowait()
    assert any(ev["type"] == "request_admin_decided" for ev in prov1_decided)
    assert any(ev["type"] == "new_referral" for ev in prov1_decided)
    assert any(ev["type"] == "notification" for ev in prov1_decided)

    assert [ev for ev in p2_stream.drain_nowait()] == []
    assert [ev for ev in prov2_stream.drain_nowait()] == []

    # 3. Patient 2 joins waitlist on prov-p7-1, then prov1 rejects req1 -> waitlist_opening -> p2
    waitlisted = test_client.post(
        "/providers/prov-p7-1/waitlist",
        headers={"Authorization": f"Bearer {p2_tok}"},
        json={"care_start_date": start.isoformat(), "care_end_date": end.isoformat()},
    )
    assert waitlisted.status_code == 201

    rejected = test_client.post(
        f"/provider/requests/{req1['id']}/respond",
        headers={"Authorization": f"Bearer {prov1_tok}"},
        json={"decision": "reject", "note": "Schedule full."},
    )
    assert rejected.status_code == 200

    assert any(ev["type"] == "request_provider_responded" for ev in admin_stream.drain_nowait())
    assert any(ev["type"] == "request_provider_responded" for ev in p1_stream.drain_nowait())
    p2_waitlist_events = p2_stream.drain_nowait()
    assert any(ev["type"] == "waitlist_opening" for ev in p2_waitlist_events)
    assert any(ev["type"] == "notification" for ev in p2_waitlist_events)
    assert [ev for ev in prov2_stream.drain_nowait()] == []

    # 4. Patient 2 creates request on prov-p7-2, backdates 75h, raises complaint -> admin SSE
    req2 = test_client.post(
        "/requests",
        headers={"Authorization": f"Bearer {p2_tok}"},
        json={
            "provider_id": "prov-p7-2",
            "care_start_date": (start + timedelta(days=1)).isoformat(),
            "care_end_date": (end + timedelta(days=1)).isoformat(),
            "care_summary": "Complaint event verification.",
            "consent_to_share": True,
            "patient_name": "Patient Two",
            "patient_phone": "9822001122",
        },
    ).json()
    admin_stream.drain_nowait()

    with session_factory() as db:
        row2 = db.get(ReferralRecordORM, req2["id"])
        assert row2 is not None
        row2.created_at = datetime.now(UTC) - timedelta(hours=75)
        db.commit()

    assert (
        test_client.post(
            f"/requests/{req2['id']}/complaint",
            headers={"Authorization": f"Bearer {p2_tok}"},
            json={"reason": "No movement on request after three days."},
        ).status_code
        == 201
    )
    admin_comp_events = admin_stream.drain_nowait()
    assert any(ev["type"] == "complaint_raised" for ev in admin_comp_events)
    assert any(ev["type"] == "notification" for ev in admin_comp_events)
    assert [ev for ev in p1_stream.drain_nowait()] == []
    assert [ev for ev in prov1_stream.drain_nowait()] == []


@pytest.mark.anyio
async def test_sse_endpoint_emits_heartbeat_and_requires_auth(phase7_client) -> None:
    _test_client, _session_factory = phase7_client
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as async_client:
        unauth = await async_client.get("/events")
        assert unauth.status_code == 401

        login = await async_client.post(
            "/auth/login",
            json={"email": "admin.p7@zenkai.care", "password": "StrongPassword123!"},
        )
        token = login.json()["access_token"]
        async with async_client.stream(
            "GET",
            "/events?heartbeat_seconds=0.1&max_events=1",
            headers={"Authorization": f"Bearer {token}"},
        ) as stream:
            assert stream.status_code == 200
            body = (await stream.aread()).decode("utf-8")
            assert ": connected" in body
            assert ": heartbeat" in body


def test_notifications_all_roles_mark_read_and_read_all(phase7_client) -> None:
    test_client, session_factory = phase7_client
    p_tok, p_sub = _signup_patient(test_client, email="bell.p7@example.in", name="Bell Patient")
    admin_tok = test_client.post(
        "/auth/login",
        json={"email": "admin.p7@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov_tok = test_client.post(
        "/auth/login",
        json={"email": "prov1.p7@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    start = date.today() + timedelta(days=5)
    req = test_client.post(
        "/requests",
        headers={"Authorization": f"Bearer {p_tok}"},
        json={
            "provider_id": "prov-p7-1",
            "care_start_date": start.isoformat(),
            "care_summary": "Notification bell test across all roles.",
            "consent_to_share": True,
            "patient_name": "Bell Patient",
            "patient_phone": "9822001122",
        },
    ).json()
    assert (
        test_client.post(
            f"/admin/requests/{req['id']}/approve",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={},
        ).status_code
        == 200
    )
    assert (
        test_client.post(
            f"/provider/requests/{req['id']}/respond",
            headers={"Authorization": f"Bearer {prov_tok}"},
            json={"decision": "accept"},
        ).status_code
        == 200
    )

    # All three roles have unread notifications with recipient_role stored
    for tok, expected_role in ((p_tok, "patient"), (prov_tok, "provider"), (admin_tok, "admin")):
        listed = test_client.get(
            "/notifications",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert listed.status_code == 200
        body = listed.json()
        assert body["unread_count"] >= 1
        assert len(body["items"]) >= 1
        assert any(item["recipient_role"] == expected_role for item in body["items"])

    # Mark all read for patient
    read_all = test_client.patch(
        "/notifications/read-all",
        headers={"Authorization": f"Bearer {p_tok}"},
    )
    assert read_all.status_code == 200
    assert read_all.json()["updated"] >= 1

    after_read_all = test_client.get(
        "/notifications",
        headers={"Authorization": f"Bearer {p_tok}"},
    )
    assert after_read_all.status_code == 200
    assert after_read_all.json()["unread_count"] == 0

    with session_factory() as db:
        rows = db.query(InAppNotificationRecordORM).filter_by(recipient_subject=p_sub).all()
        assert all(row.read_at is not None for row in rows)


def test_configured_email_outbox_queues_request_approval_and_accepted_emails(
    phase7_email_client,
) -> None:
    test_client, session_factory = phase7_email_client
    p_tok, _ = _signup_patient(test_client, email="mail.p7@example.in", name="Mail Patient")
    admin_tok = test_client.post(
        "/auth/login",
        json={"email": "admin.p7@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov_tok = test_client.post(
        "/auth/login",
        json={"email": "prov1.p7@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    start = date.today() + timedelta(days=7)
    req = test_client.post(
        "/requests",
        headers={"Authorization": f"Bearer {p_tok}"},
        json={
            "provider_id": "prov-p7-1",
            "care_start_date": start.isoformat(),
            "care_summary": "Email notification workflow verification.",
            "consent_to_share": True,
            "patient_name": "Mail Patient",
            "patient_phone": "9822001122",
            "patient_email": "mail.p7@example.in",
        },
    ).json()
    assert (
        test_client.post(
            f"/admin/requests/{req['id']}/approve",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={},
        ).status_code
        == 200
    )
    assert (
        test_client.post(
            f"/provider/requests/{req['id']}/respond",
            headers={"Authorization": f"Bearer {prov_tok}"},
            json={"decision": "accept", "note": "We will support starting Monday."},
        ).status_code
        == 200
    )

    with session_factory() as db:
        emails = db.query(NotificationOutboxRecordORM).all()
        recipients = {row.recipient for row in emails}
        assert {"ops@zenkai.care", "prov-p7-1@example.in", "mail.p7@example.in"}.issubset(
            recipients
        )
        accepted_emails = [
            row
            for row in emails
            if row.recipient == "mail.p7@example.in" and "accepted" in row.subject.lower()
        ]
        assert len(accepted_emails) >= 1
        assert "accepted your care request" in accepted_emails[0].text_body
