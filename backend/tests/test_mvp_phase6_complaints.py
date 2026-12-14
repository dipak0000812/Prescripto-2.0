import secrets
from datetime import UTC, date, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache, get_settings
from app.db.database import Base, get_db_session
from app.db.tables import (
    AuditLogRecordORM,
    InAppNotificationRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    UserRecordORM,
)
from app.main import app
from app.security.auth import hash_password
from app.services.complaints import flag_overdue_requests


def _seed_phase6_data(session_factory) -> None:
    with session_factory() as db:
        db.add_all(
            [
                UserRecordORM(
                    auth0_subject="local|admin-p6",
                    email="admin.p6@zenkai.care",
                    display_name="Admin P6",
                    roles_json=["admin"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov1-p6",
                    email="prov1.p6@zenkai.care",
                    display_name="Provider One P6",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov2-p6",
                    email="prov2.p6@zenkai.care",
                    display_name="Provider Two P6",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
            ]
        )
        for pid, sub, name, lic in (
            ("prov-p6-1", "local|prov1-p6", "Primary Elder Care P6", "MH-P6-001"),
            ("prov-p6-2", "local|prov2-p6", "Escalation Care P6", "MH-P6-002"),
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


def _build_client(monkeypatch: pytest.MonkeyPatch, *, complaint_after_hours: str = "72"):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "false")
    monkeypatch.setenv("ENABLE_AVAILABILITY_CHECKS", "true")
    monkeypatch.setenv("COMPLAINT_AFTER_HOURS", complaint_after_hours)
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    _seed_phase6_data(session_factory)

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
def phase6_client(monkeypatch: pytest.MonkeyPatch):
    test_client, session_factory = _build_client(monkeypatch, complaint_after_hours="72")
    with test_client:
        yield test_client, session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


@pytest.fixture()
def phase6_24h_client(monkeypatch: pytest.MonkeyPatch):
    test_client, session_factory = _build_client(monkeypatch, complaint_after_hours="24")
    with test_client:
        yield test_client, session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def _create_patient_and_request(
    client: TestClient,
    *,
    email: str,
    provider_id: str = "prov-p6-1",
    days_offset: int = 10,
) -> tuple[str, str, dict]:
    signup = client.post(
        "/auth/patient/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Patient Complaint Test",
        },
    )
    assert signup.status_code == 201
    token = signup.json()["access_token"]
    subject = signup.json()["user"]["subject"]
    start = date.today() + timedelta(days=days_offset)
    end = start + timedelta(days=3)
    created = client.post(
        "/requests",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "provider_id": provider_id,
            "care_start_date": start.isoformat(),
            "care_end_date": end.isoformat(),
            "care_summary": "Need dedicated home nursing support for elder recovery.",
            "consent_to_share": True,
            "patient_name": "Asha Nair",
            "patient_phone": "9822001122",
            "patient_email": email,
        },
    )
    assert created.status_code == 201
    return token, subject, created.json()


def test_patient_complaint_enforces_auth_ownership_status_and_three_day_rule(phase6_client) -> None:
    test_client, session_factory = phase6_client
    patient1_token, _, req1 = _create_patient_and_request(test_client, email="p1.c6@example.in")
    patient2_token, _, _req2 = _create_patient_and_request(
        test_client, email="p2.c6@example.in", days_offset=20
    )
    prov1_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p6@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    # Unauthenticated -> 401
    test_client.cookies.clear()
    assert (
        test_client.post(
            f"/requests/{req1['id']}/complaint",
            json={"reason": "No update after three days of waiting."},
        ).status_code
        == 401
    )
    # Wrong owner / provider -> 403
    assert (
        test_client.post(
            f"/requests/{req1['id']}/complaint",
            headers={"Authorization": f"Bearer {patient2_token}"},
            json={"reason": "Trying to complain on someone else's request."},
        ).status_code
        == 403
    )
    assert (
        test_client.post(
            f"/requests/{req1['id']}/complaint",
            headers={"Authorization": f"Bearer {prov1_token}"},
            json={"reason": "Provider cannot raise patient complaint."},
        ).status_code
        == 403
    )

    # Fresh request (<72h) -> can_complain=False and 409 on submit
    assert req1["can_complain"] is False
    too_early = test_client.post(
        f"/requests/{req1['id']}/complaint",
        headers={"Authorization": f"Bearer {patient1_token}"},
        json={"reason": "Need urgent response from administrator."},
    )
    assert too_early.status_code == 409

    # Backdate created_at by 73 hours -> now eligible
    with session_factory() as db:
        ref = db.get(ReferralRecordORM, req1["id"])
        assert ref is not None
        ref.created_at = datetime.now(UTC) - timedelta(hours=73)
        db.commit()

    refreshed = test_client.get(
        f"/requests/{req1['id']}",
        headers={"Authorization": f"Bearer {patient1_token}"},
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["can_complain"] is True

    raised = test_client.post(
        f"/requests/{req1['id']}/complaint",
        headers={"Authorization": f"Bearer {patient1_token}"},
        json={"reason": "Over 72 hours elapsed with no accepted provider yet."},
    )
    assert raised.status_code == 201
    complaint = raised.json()
    assert complaint["referral_id"] == req1["id"]
    assert complaint["status"] == "open"
    assert complaint["request_status"] == "complaint_raised"
    assert "72 hours" in complaint["reason"]

    # Duplicate open complaint rejected -> 409
    duplicate = test_client.post(
        f"/requests/{req1['id']}/complaint",
        headers={"Authorization": f"Bearer {patient1_token}"},
        json={"reason": "Submitting a duplicate emergency complaint."},
    )
    assert duplicate.status_code == 409

    # Request detail & tracking timeline include complaint_raised event and can_complain=False
    detail_after = test_client.get(
        f"/requests/{req1['id']}",
        headers={"Authorization": f"Bearer {patient1_token}"},
    )
    assert detail_after.status_code == 200
    detail_body = detail_after.json()
    assert detail_body["status"] == "complaint_raised"
    assert detail_body["can_complain"] is False
    assert [ev["event"] for ev in detail_body["events"]][-1] == "complaint_raised"

    # Patient's own complaints list is scoped strictly to their account
    mine_p1 = test_client.get(
        "/requests/complaints/mine",
        headers={"Authorization": f"Bearer {patient1_token}"},
    )
    assert mine_p1.status_code == 200
    assert len(mine_p1.json()) == 1
    assert mine_p1.json()[0]["id"] == complaint["id"]

    mine_p2 = test_client.get(
        "/requests/complaints/mine",
        headers={"Authorization": f"Bearer {patient2_token}"},
    )
    assert mine_p2.status_code == 200
    assert mine_p2.json() == []


def test_configurable_complaint_after_hours_and_accepted_exclusion(phase6_24h_client) -> None:
    test_client, session_factory = phase6_24h_client
    p_tok, _, req_old = _create_patient_and_request(
        test_client, email="old24@example.in", days_offset=5
    )
    p2_tok, _, req_accepted = _create_patient_and_request(
        test_client, email="acc24@example.in", days_offset=15
    )

    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p6@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p6@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    # Approve and accept req_accepted, then backdate 40h (> 24h) -> still cannot complain
    assert (
        test_client.post(
            f"/admin/requests/{req_accepted['id']}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={},
        ).status_code
        == 200
    )
    assert (
        test_client.post(
            f"/provider/requests/{req_accepted['id']}/respond",
            headers={"Authorization": f"Bearer {prov_token}"},
            json={"decision": "accept", "note": "Confirmed."},
        ).status_code
        == 200
    )

    with session_factory() as db:
        old_ref = db.get(ReferralRecordORM, req_old["id"])
        acc_ref = db.get(ReferralRecordORM, req_accepted["id"])
        assert old_ref is not None and acc_ref is not None
        old_ref.created_at = datetime.now(UTC) - timedelta(hours=25)
        acc_ref.created_at = datetime.now(UTC) - timedelta(hours=40)
        db.commit()

    # After 25h when COMPLAINT_AFTER_HOURS=24, patient can raise complaint
    ok_resp = test_client.post(
        f"/requests/{req_old['id']}/complaint",
        headers={"Authorization": f"Bearer {p_tok}"},
        json={"reason": "Threshold configured to 24h has elapsed."},
    )
    assert ok_resp.status_code == 201

    # Accepted request > 24h still blocked -> 409
    blocked_acc = test_client.post(
        f"/requests/{req_accepted['id']}/complaint",
        headers={"Authorization": f"Bearer {p2_tok}"},
        json={"reason": "Should not allow complaining after provider accepted."},
    )
    assert blocked_acc.status_code == 409


def test_background_job_flags_overdue_requests_idempotently(phase6_client) -> None:
    test_client, session_factory = phase6_client
    _tok1, _, req_overdue = _create_patient_and_request(
        test_client, email="overdue@example.in", days_offset=6
    )
    _tok2, _, req_fresh = _create_patient_and_request(
        test_client, email="fresh@example.in", days_offset=12
    )
    _tok3, _, req_accepted = _create_patient_and_request(
        test_client, email="done@example.in", days_offset=20
    )

    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p6@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    prov_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p6@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    assert (
        test_client.post(
            f"/admin/requests/{req_accepted['id']}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={},
        ).status_code
        == 200
    )
    assert (
        test_client.post(
            f"/provider/requests/{req_accepted['id']}/respond",
            headers={"Authorization": f"Bearer {prov_token}"},
            json={"decision": "accept"},
        ).status_code
        == 200
    )

    with session_factory() as db:
        overdue_row = db.get(ReferralRecordORM, req_overdue["id"])
        accepted_row = db.get(ReferralRecordORM, req_accepted["id"])
        assert overdue_row is not None and accepted_row is not None
        overdue_row.created_at = datetime.now(UTC) - timedelta(hours=74)
        accepted_row.created_at = datetime.now(UTC) - timedelta(hours=80)
        db.commit()

    with session_factory() as db:
        flagged = flag_overdue_requests(db, settings=get_settings())
        assert flagged == 1
        # Second pass must be idempotent
        flagged_again = flag_overdue_requests(db, settings=get_settings())
        assert flagged_again == 0

        overdue_after = db.get(ReferralRecordORM, req_overdue["id"])
        fresh_after = db.get(ReferralRecordORM, req_fresh["id"])
        acc_after = db.get(ReferralRecordORM, req_accepted["id"])
        assert overdue_after is not None and overdue_after.flagged_overdue_at is not None
        assert fresh_after is not None and fresh_after.flagged_overdue_at is None
        assert acc_after is not None and acc_after.flagged_overdue_at is None

        overdue_notes = (
            db.query(InAppNotificationRecordORM)
            .filter_by(recipient_subject="local|admin-p6", notification_type="request_overdue")
            .all()
        )
        assert len(overdue_notes) == 1
        assert overdue_notes[0].resource_id == req_overdue["id"]

        ev_types = [
            ev.event
            for ev in db.query(ReferralEventRecordORM)
            .filter_by(referral_id=req_overdue["id"])
            .all()
        ]
        assert "flagged_overdue" in ev_types

    # /admin/requests?overdue=true exposes flagged requests
    overdue_queue = test_client.get(
        "/admin/requests?overdue=true&page=1",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert overdue_queue.status_code == 200
    assert overdue_queue.json()["total"] == 1
    assert overdue_queue.json()["items"][0]["id"] == req_overdue["id"]
    assert overdue_queue.json()["items"][0]["flagged_overdue_at"] is not None


def test_admin_complaints_queue_actions_and_dashboard_metrics(phase6_client) -> None:
    test_client, session_factory = phase6_client
    p_tok, p_sub, req = _create_patient_and_request(
        test_client, email="adminflow@example.in", provider_id="prov-p6-1", days_offset=8
    )
    prov_token = test_client.post(
        "/auth/login",
        json={"email": "prov1.p6@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]
    admin_token = test_client.post(
        "/auth/login",
        json={"email": "admin.p6@zenkai.care", "password": "StrongPassword123!"},
    ).json()["access_token"]

    # Permissions check on admin complaints endpoints
    test_client.cookies.clear()
    assert test_client.get("/admin/complaints").status_code == 401
    assert (
        test_client.get(
            "/admin/complaints", headers={"Authorization": f"Bearer {p_tok}"}
        ).status_code
        == 403
    )
    assert (
        test_client.get(
            "/admin/complaints", headers={"Authorization": f"Bearer {prov_token}"}
        ).status_code
        == 403
    )

    with session_factory() as db:
        ref = db.get(ReferralRecordORM, req["id"])
        assert ref is not None
        ref.created_at = datetime.now(UTC) - timedelta(hours=75)
        db.commit()

    complaint_res = test_client.post(
        f"/requests/{req['id']}/complaint",
        headers={"Authorization": f"Bearer {p_tok}"},
        json={"reason": "No response from initial care provider after 3 days."},
    )
    assert complaint_res.status_code == 201
    complaint_id = complaint_res.json()["id"]

    # Admin lists open complaints + searches by request_code
    listed = test_client.get(
        f"/admin/complaints?status=open&q={req['request_code']}&page=1",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == complaint_id

    detail = test_client.get(
        f"/admin/complaints/{complaint_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert detail.status_code == 200
    assert detail.json()["request_code"] == req["request_code"]

    # Contact patient (requires valid non-empty message)
    assert (
        test_client.post(
            f"/admin/complaints/{complaint_id}/contact",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"message": "  "},
        ).status_code
        == 422
    )
    contacted = test_client.post(
        f"/admin/complaints/{complaint_id}/contact",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"message": "We escalated your request and are assigning Escalation Care P6."},
    )
    assert contacted.status_code == 200

    # Reassign from complaint to prov-p6-2
    reassigned = test_client.post(
        f"/admin/complaints/{complaint_id}/reassign",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "provider_id": "prov-p6-2",
            "note": "Reassigned to Escalation Care P6 for immediate intake.",
        },
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["reassigned_provider_id"] == "prov-p6-2"
    assert reassigned.json()["request_status"] == "sent_to_provider"

    # Resolve complaint with required note
    assert (
        test_client.post(
            f"/admin/complaints/{complaint_id}/resolve",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"note": " "},
        ).status_code
        == 422
    )
    resolved = test_client.post(
        f"/admin/complaints/{complaint_id}/resolve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"note": "Reassigned and confirmed family received next steps."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_by"] == "local|admin-p6"
    assert "confirmed" in resolved.json()["resolution_note"]

    # Re-resolving returns 409
    again = test_client.post(
        f"/admin/complaints/{complaint_id}/resolve",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"note": "Duplicate close attempt."},
    )
    assert again.status_code == 409

    # Dashboard & analytics reflect real counts
    dash = test_client.get(
        "/admin/dashboard",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert dash.status_code == 200
    assert dash.json()["open_complaints"] == 0

    analytics = test_client.get(
        "/admin/analytics?days=7",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert analytics.status_code == 200
    assert sum(point["count"] for point in analytics.json()["complaints_created"]) == 1

    # Audit log & patient notifications recorded all steps
    with session_factory() as db:
        user_notes = db.query(InAppNotificationRecordORM).filter_by(recipient_subject=p_sub).all()
        note_types = {n.notification_type for n in user_notes}
        assert {"complaint_message", "request_reassigned", "complaint_resolved"}.issubset(
            note_types
        )
        audit_actions = {a.action for a in db.query(AuditLogRecordORM).all()}
        assert {
            "raise_complaint",
            "contact_complaint_user",
            "reassign_request",
            "resolve_complaint",
        }.issubset(audit_actions)
