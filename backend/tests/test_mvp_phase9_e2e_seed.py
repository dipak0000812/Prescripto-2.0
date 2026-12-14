import asyncio
import json
import secrets
from datetime import date, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cli import seed_dev
from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import (
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ProviderWaitlistRecordORM,
    ReferralRecordORM,
    RequestComplaintRecordORM,
    RequestEventRecordORM,
    UserRecordORM,
)
from app.main import app
from app.security.auth import hash_password
from app.services.events import event_broker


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
def phase9_db(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("SEED_DEMO_PROVIDERS", "false")
    monkeypatch.setenv("ENABLE_AVAILABILITY_CHECKS", "true")
    monkeypatch.setenv("COMPLAINT_AFTER_HOURS", "72")
    clear_settings_cache()
    event_broker.reset()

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
    event_broker.reset()
    app.dependency_overrides.clear()
    engine.dispose()
    clear_settings_cache()


def test_seed_dev_populates_mvp_patients_zk_requests_complaints_waitlist_and_charts(
    phase9_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    for non_local in ("evaluation", "staging", "production"):
        monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", non_local)
        clear_settings_cache()
        with pytest.raises(RuntimeError, match="ZENKAI_DEPLOYMENT_MODE must be set to 'local'"):
            seed_dev(session_factory=phase9_db)

    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    clear_settings_cache()
    summary = seed_dev(session_factory=phase9_db)
    assert "patient" in summary.lower()

    with phase9_db() as db:
        patients = [
            user for user in db.query(UserRecordORM).all() if "patient" in (user.roles_json or [])
        ]
        assert len(patients) >= 2
        refs = db.query(ReferralRecordORM).all()
        assert len(refs) == 10
        assert all(ref.request_code and ref.request_code.startswith("ZK-") for ref in refs)
        assert db.query(RequestComplaintRecordORM).count() >= 1
        assert db.query(ProviderWaitlistRecordORM).count() >= 1
        assert db.query(RequestEventRecordORM).count() >= 10
        prov = db.get(ProviderRecordORM, "seed-local-provider-approved")
        assert prov is not None and prov.bio and (prov.capacity or 0) >= 1


@pytest.mark.anyio
async def test_phase9_full_e2e_live_request_timeline_and_second_user_waitlist(phase9_db) -> None:
    with phase9_db() as db:
        db.add_all(
            [
                UserRecordORM(
                    auth0_subject="local|admin-p9",
                    email="admin.p9@zenkai.care",
                    display_name="Phase 9 Admin",
                    roles_json=["admin"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
                UserRecordORM(
                    auth0_subject="local|prov-p9",
                    email="prov.p9@zenkai.care",
                    display_name="Sahyadri E2E Care",
                    roles_json=["provider_applicant", "provider"],
                    password_hash=hash_password("StrongPassword123!"),
                    is_active=True,
                ),
            ]
        )
        db.add(
            ProviderRecordORM(
                id="prov-p9-1",
                name="Sahyadri E2E Care",
                provider_type="home_care",
                verification_status="verified",
                is_active=True,
                user_id="local|prov-p9",
                bio="Dedicated geriatric nurses across Pune.",
                service_areas_json=["Kothrud", "Karve Nagar"],
                capacity=1,
                contact_json={"email": "care@sahyadri.in", "phone": "+919822001122"},
                payload_json={
                    "id": "prov-p9-1",
                    "name": "Sahyadri E2E Care",
                    "provider_type": "home_care",
                    "address": {
                        "street": "Karve Rd",
                        "city": "Pune",
                        "state": "MH",
                        "postal_code": "411038",
                    },
                    "pricing": {"monthly_min": 22000, "monthly_max": 35000},
                    "languages": ["Marathi", "English"],
                    "availability": {"status": "accepting_referrals"},
                },
            )
        )
        db.add(
            ProviderApplicationRecordORM(
                auth0_subject="local|prov-p9",
                organization_name="Sahyadri E2E Care",
                contact_name="Dr. Meera",
                contact_email="care@sahyadri.in",
                contact_phone="+919822001122",
                license_number="MH-P9-001",
                license_authority="MNC",
                profile_json={
                    "provider_type": "home_care",
                    "address": {
                        "street": "Karve Rd",
                        "city": "Pune",
                        "state": "MH",
                        "postal_code": "411038",
                    },
                    "pricing": {"monthly_min": 22000, "monthly_max": 35000},
                    "languages": ["Marathi", "English"],
                },
                status="approved",
                provider_id="prov-p9-1",
            )
        )
        db.commit()

    async def listen_for_event(
        client: httpx.AsyncClient, expected_type: str, *, max_events: int = 1
    ) -> dict:
        async with client.stream("GET", f"/events?max_events={max_events}") as response:
            assert response.status_code == 200
            event_name = ""
            async for line in response.aiter_lines():
                if line.startswith("event:"):
                    event_name = line.split(":", 1)[1].strip()
                elif line.startswith("data:") and event_name == expected_type:
                    return json.loads(line.split(":", 1)[1].strip())
        return {}

    start = date.today() + timedelta(days=14)
    end = start + timedelta(days=4)
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as patient1_client,
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as patient2_client,
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as admin_client,
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as provider_client,
    ):
        # Log in Admin + Provider; Patient 1 signs up
        assert (
            await admin_client.post(
                "/auth/login",
                json={"email": "admin.p9@zenkai.care", "password": "StrongPassword123!"},
            )
        ).status_code == 200
        assert (
            await provider_client.post(
                "/auth/login",
                json={"email": "prov.p9@zenkai.care", "password": "StrongPassword123!"},
            )
        ).status_code == 200
        p1_signup = await patient1_client.post(
            "/auth/patient/signup",
            json={
                "email": "patient1.p9@example.in",
                "password": "StrongPassword123!",
                "full_name": "Asha Deshmukh",
            },
        )
        assert p1_signup.status_code == 201

        # Verify public provider profile is Available
        pub = await patient1_client.get(
            f"/providers/prov-p9-1/public?start_date={start.isoformat()}&end_date={end.isoformat()}"
        )
        assert pub.status_code == 200
        assert pub.json()["availability_status"] == "available"

        # 1. Admin listens for request_created -> Patient 1 selects provider & submits request
        admin_req_task = asyncio.create_task(listen_for_event(admin_client, "request_created"))
        await asyncio.sleep(0.05)

        created_res = await patient1_client.post(
            "/requests",
            json={
                "provider_id": "prov-p9-1",
                "care_start_date": start.isoformat(),
                "care_end_date": end.isoformat(),
                "care_summary": "Post-discharge physiotherapy and vitals monitoring.",
                "consent_to_share": True,
                "patient_name": "Asha Deshmukh",
                "patient_phone": "9822001122",
                "patient_email": "patient1.p9@example.in",
            },
        )
        assert created_res.status_code == 201
        req = created_res.json()
        request_id = req["id"]
        request_code = req["request_code"]
        assert request_code.startswith("ZK-")

        admin_evt = await asyncio.wait_for(admin_req_task, timeout=3.0)
        assert admin_evt["type"] == "request_created"

        # 2. Admin marks seen & approves -> Patient 1 & Provider both get live updates
        assert (await admin_client.post(f"/admin/requests/{request_id}/seen")).status_code == 200
        p1_approve_task = asyncio.create_task(
            listen_for_event(patient1_client, "request_admin_decided")
        )
        prov_new_task = asyncio.create_task(
            listen_for_event(provider_client, "new_referral", max_events=2)
        )
        await asyncio.sleep(0.05)

        approved_res = await admin_client.post(
            f"/admin/requests/{request_id}/approve",
            json={"note": "Verified care summary and dates."},
        )
        assert approved_res.status_code == 200
        assert (await asyncio.wait_for(p1_approve_task, timeout=3.0))["data"][
            "status"
        ] == "sent_to_provider"
        assert (await asyncio.wait_for(prov_new_task, timeout=3.0))["data"][
            "provider_id"
        ] == "prov-p9-1"

        # 3. Provider sees approved request, marks seen & accepts -> Patient 1 notified live
        prov_inbox = await provider_client.get("/provider/requests")
        assert prov_inbox.status_code == 200
        assert [row["id"] for row in prov_inbox.json()] == [request_id]
        assert (
            await provider_client.post(f"/provider/requests/{request_id}/seen")
        ).status_code == 200

        p1_resp_task = asyncio.create_task(
            listen_for_event(patient1_client, "request_provider_responded")
        )
        await asyncio.sleep(0.05)

        accepted_res = await provider_client.post(
            f"/provider/requests/{request_id}/respond",
            json={"decision": "accept", "note": "Nurse team scheduled from day one."},
        )
        assert accepted_res.status_code == 200
        assert accepted_res.json()["status"] == "accepted_by_provider"
        assert (await asyncio.wait_for(p1_resp_task, timeout=3.0))["data"][
            "status"
        ] == "accepted_by_provider"

        # 4. Patient timeline & non-PII public lookup show every step
        detail = await patient1_client.get(f"/requests/{request_id}")
        assert detail.status_code == 200
        event_names = [ev["event"] for ev in detail.json()["events"]]
        for step in (
            "submitted",
            "seen_by_admin",
            "approved_by_admin",
            "sent_to_provider",
            "seen_by_provider",
            "accepted_by_provider",
        ):
            assert step in event_names

        pub_track = await patient2_client.get(f"/requests/status?code={request_code}")
        assert pub_track.status_code == 200
        assert "Asha" not in pub_track.text
        assert pub_track.json()["raw_status"] == "accepted_by_provider"

        # 5. Second patient checks same provider/dates -> Booked until end_date, joins waitlist
        p2_signup = await patient2_client.post(
            "/auth/patient/signup",
            json={
                "email": "patient2.p9@example.in",
                "password": "StrongPassword123!",
                "full_name": "Vikram Rao",
            },
        )
        assert p2_signup.status_code == 201

        pub_booked = await patient2_client.get(
            f"/providers/prov-p9-1/public?start_date={start.isoformat()}&end_date={end.isoformat()}"
        )
        assert pub_booked.status_code == 200
        assert pub_booked.json()["availability_status"] == "booked_until"
        assert pub_booked.json()["booked_until"] == end.isoformat()

        waitlist_res = await patient2_client.post(
            "/providers/prov-p9-1/waitlist",
            json={"care_start_date": start.isoformat(), "care_end_date": end.isoformat()},
        )
        assert waitlist_res.status_code == 201
        assert waitlist_res.json()["status"] == "waiting"

        # Overlapping request from second patient hits 409 unavailable on admin approve
        req2_res = await patient2_client.post(
            "/requests",
            json={
                "provider_id": "prov-p9-1",
                "care_start_date": start.isoformat(),
                "care_end_date": end.isoformat(),
                "care_summary": "Overlapping recovery support.",
                "consent_to_share": True,
                "patient_name": "Vikram Rao",
                "patient_phone": "9822001133",
            },
        )
        assert req2_res.status_code == 201
        assert req2_res.json()["availability_warning"]
        conflict = await admin_client.post(
            f"/admin/requests/{req2_res.json()['id']}/approve",
            json={},
        )
        assert conflict.status_code == 409
