import asyncio
import json

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cli import seed_dev
from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import (
    IntakeRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    SessionRecord,
    UserRecordORM,
)
from app.main import app
from app.security.auth import hash_password


def _make_memory_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, factory


@pytest.fixture()
def isolated_db(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", "phase3-e2e-secret-key-with-plenty-of-length-123456")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "development")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "true")
    clear_settings_cache()

    engine, factory = _make_memory_db()

    def override_db():
        db = factory()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db_session] = override_db
    yield factory
    app.dependency_overrides.clear()
    engine.dispose()
    clear_settings_cache()


def test_seed_dev_refuses_outside_local_mode(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    for mode in ("development", "evaluation", "staging", "production"):
        monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", mode)
        clear_settings_cache()
        with pytest.raises(RuntimeError, match="ZENKAI_DEPLOYMENT_MODE must be set to 'local'"):
            seed_dev(session_factory=isolated_db)


def test_seed_dev_creates_admin_three_providers_and_ten_referrals(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    clear_settings_cache()

    summary = seed_dev(session_factory=isolated_db)
    assert "3 provider applications" in summary
    assert "10 referrals" in summary

    with isolated_db() as db:
        admins = [
            user
            for user in db.query(UserRecordORM).all()
            if "admin" in (user.roles_json or [])
        ]
        assert len(admins) == 1
        apps = db.query(ProviderApplicationRecordORM).all()
        statuses = {item.status for item in apps}
        assert statuses == {"approved", "pending_review", "rejected"}
        assert db.query(ReferralRecordORM).count() == 10
        assert db.query(ProviderRecordORM).filter_by(verification_status="demo").count() == 0

    # Running seed-dev twice remains idempotent
    seed_dev(session_factory=isolated_db)
    with isolated_db() as db:
        assert db.query(ReferralRecordORM).count() == 10


def test_end_to_end_live_flow_no_demo_data_leaks(isolated_db) -> None:
    async def _run() -> None:
        with isolated_db() as db:
            db.add(
                UserRecordORM(
                    auth0_subject="local|admin-e2e",
                    email="admin@zenkai.test",
                    display_name="E2E Admin",
                    roles_json=["admin"],
                    password_hash=hash_password("AdminPass123!"),
                    is_active=True,
                )
            )
            db.commit()

        transport = httpx.ASGITransport(app=app)
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://testserver") as provider_client,
            httpx.AsyncClient(transport=transport, base_url="http://testserver") as admin_client,
            httpx.AsyncClient(transport=transport, base_url="http://testserver") as patient_client,
        ):
            # 1. Verify no demo providers are seeded when PUBLIC_DEMO_MODE=false
            runtime_resp = await patient_client.get("/runtime-config.js")
            assert '"publicDemo": false' in runtime_resp.text

            # 2. Provider signs up strictly as provider_applicant
            signup_resp = await provider_client.post(
                "/auth/signup",
                json={
                    "email": "seva.e2e@provider.in",
                    "password": "ProviderPass123!",
                    "full_name": "Seva Pune Care",
                    "role": "provider_applicant",
                },
            )
            assert signup_resp.status_code == 201
            assert signup_resp.json()["user"]["roles"] == ["provider_applicant"]

            # 3. Admin logs in and opens SSE listener; Provider opens SSE listener
            admin_login = await admin_client.post(
                "/auth/login",
                json={"email": "admin@zenkai.test", "password": "AdminPass123!"},
            )
            assert admin_login.status_code == 200

            async def listen_for_event(client: httpx.AsyncClient, expected_type: str) -> dict:
                async with client.stream("GET", "/events?max_events=1") as response:
                    assert response.status_code == 200
                    event_name = ""
                    async for line in response.aiter_lines():
                        if line.startswith("event:"):
                            event_name = line.split(":", 1)[1].strip()
                        elif line.startswith("data:") and event_name == expected_type:
                            return json.loads(line.split(":", 1)[1].strip())
                return {}

            admin_listener = asyncio.create_task(
                listen_for_event(admin_client, "application_submitted")
            )
            await asyncio.sleep(0.05)

            # 4. Provider submits application
            app_resp = await provider_client.post(
                "/providers",
                json={
                    "organization_name": "Seva Pune Care",
                    "contact_name": "Dr. Meera",
                    "contact_email": "seva.e2e@provider.in",
                    "contact_phone": "+919822001122",
                    "license_number": "MH-E2E-101",
                    "license_authority": "MNC",
                    "profile": {
                        "provider_type": "home_care",
                        "address": {
                            "street": "FC Road",
                            "city": "Pune",
                            "state": "MH",
                            "postal_code": "411004",
                        },
                        "service_area_km": 20,
                        "care_levels": ["post_stroke"],
                        "supports": {"mobility": True},
                        "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                        "payment_options": ["monthly"],
                        "languages": ["Marathi", "English"],
                        "amenities": [],
                        "availability": {"status": "accepting_referrals"},
                    },
                },
            )
            assert app_resp.status_code == 201
            app_id = app_resp.json()["id"]

            submitted_event = await asyncio.wait_for(admin_listener, timeout=3.0)
            assert submitted_event["type"] == "application_submitted"
            assert submitted_event["data"]["application_id"] == app_id

            # 5. Provider listens for live decision; Admin approves application
            provider_listener = asyncio.create_task(
                listen_for_event(provider_client, "application_decided")
            )
            await asyncio.sleep(0.05)

            approve_resp = await admin_client.post(
                f"/admin/provider-applications/{app_id}/approve",
                json={"verification_notes": "Checked Maharashtra council registry."},
            )
            assert approve_resp.status_code == 200
            provider_id = approve_resp.json()["provider_id"]
            assert provider_id is not None

            decided_event = await asyncio.wait_for(provider_listener, timeout=3.0)
            assert decided_event["data"]["status"] == "approved"

            mine_resp = await provider_client.get("/providers/mine")
            assert mine_resp.status_code == 200
            assert mine_resp.json()[0]["status"] == "approved"

            # 6. Anonymous patient creates care intake session, matches, and confirms referral
            sess_resp = await patient_client.post("/sessions")
            assert sess_resp.status_code == 200
            session_id = sess_resp.json()["session_id"]

            # Confirm zero demo providers exist in the database
            providers_resp = await admin_client.get("/admin/providers")
            assert len(providers_resp.json()) == 1
            assert providers_resp.json()[0]["verification_status"] == "verified"

            with isolated_db() as db:
                sess_row = db.get(SessionRecord, session_id)
                assert sess_row is not None
                sess_row.current_state = "CONFIRM_SUMMARY"
                intake_row = db.query(IntakeRecordORM).filter_by(session_id=session_id).one()
                intake_row.completion_percent = 100
                intake_row.current_state = "CONFIRM_SUMMARY"
                intake_row.structured_json = {
                    "caller": {
                        "name": "Amit Kulkarni",
                        "phone": "+919822990011",
                        "relationship_to_care_recipient": "Son",
                    },
                    "care_recipient": {"age": 78},
                    "location_preferences": {"preferred_city": "Pune", "postal_code": "411004"},
                    "care_needs": {"notes": "post stroke home nursing assistance"},
                    "timing": {"urgency": "within_30_days"},
                    "financial": {"monthly_budget_max": 35000},
                    "preferences": {"language_preferences": ["Marathi"]},
                    "consent": {
                        "consent_to_store_information": True,
                        "consent_to_contact": True,
                    },
                }
                db.commit()

            match_resp = await patient_client.post(
                f"/sessions/{session_id}/messages",
                json={"content": "Yes, that sounds accurate."},
            )
            assert match_resp.status_code == 200
            matched_ids = [m["provider_id"] for m in match_resp.json().get("matches", [])]
            assert matched_ids == [provider_id]

            sel_resp = await patient_client.post(
                f"/sessions/{session_id}/select-provider",
                json={"provider_id": provider_id},
            )
            assert sel_resp.status_code == 200

            conf_resp = await patient_client.post(
                f"/sessions/{session_id}/confirm-referral",
                json={"share_consent": True, "send_directly": True},
            )
            assert conf_resp.status_code == 200
            tracking_code = conf_resp.json()["tracking_code"]
            referral_id = conf_resp.json()["reference_id"]
            assert tracking_code.startswith("ZNK-")

            # 7. Provider lists incoming referrals and accepts
            ref_list = await provider_client.get("/provider/referrals")
            assert ref_list.status_code == 200
            assert len(ref_list.json()) == 1
            assert ref_list.json()[0]["tracking_code"] == tracking_code

            respond_resp = await provider_client.post(
                f"/provider/referrals/{referral_id}/respond",
                json={"decision": "accept", "note": "Intake nurse available tomorrow 10am."},
            )
            assert respond_resp.status_code == 200
            assert respond_resp.json()["status"] == "provider_accepted"

            # 8. Public request tracking returns accepted without auth
            track_resp = await patient_client.get(f"/requests/status?code={tracking_code}")
            assert track_resp.status_code == 200
            assert track_resp.json()["status"] == "accepted"
            assert track_resp.json()["provider_name"] == "Seva Pune Care"

    asyncio.run(_run())
