from datetime import date

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base, get_db_session
from app.db.tables import ProviderRecordORM, UserRecordORM
from app.main import app
from app.security.auth import hash_password


@pytest.fixture()
def contract_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("FAMILY_PROFILE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("JWT_SECRET", "test-secret-contract-regression-key")
    clear_settings_cache()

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
    with TestClient(app) as client:
        yield client, session_factory
    app.dependency_overrides.clear()
    clear_settings_cache()


def test_public_provider_endpoints_include_address_and_verified_badge_alongside_flat_fields(
    contract_client,
) -> None:
    client, session_factory = contract_client
    with session_factory() as db:
        db.add(
            ProviderRecordORM(
                id="prov-contract-1",
                name="Sahyadri Elder Care",
                provider_type="home_care",
                bio="Specialized geriatric care.",
                capacity=2,
                service_areas_json=["Deccan", "Kothrud"],
                verification_status="verified",
                is_active=True,
                contact_json={"email": "care@sahyadri.local"},
                payload_json={
                    "id": "prov-contract-1",
                    "name": "Sahyadri Elder Care",
                    "provider_type": "home_care",
                    "address": {
                        "street": "14 Law College Road",
                        "city": "Pune",
                        "state": "Maharashtra",
                        "postal_code": "411004",
                    },
                    "service_area_km": 20,
                    "care_levels": ["post_stroke"],
                    "supports": {"mobility": True},
                    "pricing": {"monthly_min": 20000, "monthly_max": 35000},
                    "payment_options": ["monthly"],
                    "languages": ["Marathi", "English"],
                    "amenities": ["Wheelchair ramp"],
                    "availability": {"status": "accepting_referrals"},
                    "referral": {"eligible": True, "estimated_bounty": 0},
                    "quality": {"rating": 4.8, "review_count": 10, "license_status": "verified"},
                },
            )
        )
        db.commit()

    list_res = client.get(f"/providers/public?start_date={date.today().isoformat()}")
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    row = items[0]
    assert row["city"] == "Pune"
    assert row["address"] == {
        "street": "14 Law College Road",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411004",
    }
    assert row["verified"] is True
    assert row["verified_badge"] is True

    detail_res = client.get("/providers/prov-contract-1/public")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["address"]["street"] == "14 Law College Road"
    assert detail["verified_badge"] is True


def test_patient_profile_roundtrips_extended_dashboard_fields_and_keeps_core_equality(
    contract_client,
) -> None:
    client, session_factory = contract_client
    with session_factory() as db:
        db.add(
            UserRecordORM(
                auth0_subject="local|patient-contract-1",
                email="patient.contract@example.in",
                display_name="Dipak Dhangar",
                roles_json=["patient"],
                password_hash=hash_password("StrongPassword123!"),
                is_active=True,
            )
        )
        db.commit()

    login_res = client.post(
        "/auth/login",
        json={"email": "patient.contract@example.in", "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200

    assert client.get("/account/patient-profile").json() is None

    extended = {
        "display_name": "Dipak Dhangar",
        "phone": "9822001122",
        "relationship_to_recipient": "Grandson",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411004",
        "care_recipient_age": 74,
        "medical_notes": "Post-stroke physiotherapy and daily medication supervision.",
    }
    put_res = client.put("/account/patient-profile", json=extended)
    assert put_res.status_code == 200
    body = put_res.json()
    assert body["phone"] == "+919822001122"
    assert body["care_recipient_age"] == 74
    assert body["medical_notes"] == extended["medical_notes"]

    get_res = client.get("/account/patient-profile")
    assert get_res.status_code == 200
    assert get_res.json()["care_recipient_age"] == 74


def test_provider_application_normalizes_leading_zero_indian_phone(
    contract_client,
) -> None:
    client, _ = contract_client
    signup = client.post(
        "/auth/signup",
        json={
            "email": "applicant.zero@example.in",
            "password": "StrongPassword123!",
            "full_name": "Sunita Joshi",
            "role": "provider_applicant",
        },
    )
    assert signup.status_code == 201

    res = client.post(
        "/providers",
        json={
            "organization_name": "Nirmal Home Care",
            "contact_name": "Sunita Joshi",
            "contact_email": "ops@nirmalcare.in",
            "contact_phone": "09822001122",
            "license_number": "MH-2026-999",
            "license_authority": "Maharashtra State Council",
            "profile": {
                "provider_type": "home_care",
                "address": {
                    "street": "Lane 5",
                    "city": "Pune",
                    "state": "Maharashtra",
                    "postal_code": "411001",
                },
                "service_area_km": 15,
                "pricing": {"monthly_min": 18000, "monthly_max": 30000},
                "languages": ["Marathi", "English"],
            },
        },
    )
    assert res.status_code == 201
    assert res.json()["contact_phone"] == "+919822001122"
