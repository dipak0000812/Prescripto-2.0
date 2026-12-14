import json
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.database import Base
from app.db.tables import ProviderRecordORM
from app.models.provider import ProviderRecord
from app.services.provider_loader import load_providers_from_seed


def test_provider_record_parses_seed_entry() -> None:
    seed_path = Path(__file__).resolve().parents[2] / "data" / "providers.json"
    providers = json.loads(seed_path.read_text())
    provider = ProviderRecord.model_validate(providers[0])
    assert provider.id
    assert provider.name
    assert provider.pricing.monthly_min >= 0


def test_provider_seed_has_minimum_variety() -> None:
    seed_path = Path(__file__).resolve().parents[2] / "data" / "providers.json"
    providers = [ProviderRecord.model_validate(p) for p in json.loads(seed_path.read_text())]
    types = {p.provider_type for p in providers}
    assert len(providers) >= 15
    assert "home_care" in types
    assert "assisted_living" in types
    assert "memory_care" in types
    assert "skilled_nursing" in types
    assert "hospice" in types


def test_provider_seed_covers_requested_indian_pin_codes_and_contact_ranges() -> None:
    seed_path = Path(__file__).resolve().parents[2] / "data" / "providers.json"
    providers = [ProviderRecord.model_validate(p) for p in json.loads(seed_path.read_text())]
    required_pins = {
        "411038",
        "411045",
        "411001",
        "411028",
        "411004",
        "400053",
        "400076",
        "400050",
        "400601",
        "560038",
        "560034",
        "110016",
        "122002",
    }

    assert 25 <= len(providers) <= 30
    assert required_pins <= {provider.address.postal_code for provider in providers}
    assert all({"English", "Hindi", "Marathi"} <= set(provider.languages) for provider in providers)
    assert all(
        18_000 <= provider.pricing.monthly_min <= provider.pricing.monthly_max <= 85_000
        for provider in providers
    )
    assert all(provider.notes and "+91-" in provider.notes for provider in providers)
    assert any("per session" in provider.notes.lower() for provider in providers)


def test_provider_seed_refreshes_existing_database_records() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    seed_path = Path(__file__).resolve().parents[2] / "data" / "providers.json"
    seed_entry = json.loads(seed_path.read_text())[0]

    with Session(engine) as session:
        session.add(
            ProviderRecordORM(
                id=seed_entry["id"],
                name="Outdated provider",
                provider_type="home_care",
                payload_json={"id": seed_entry["id"]},
            )
        )
        session.commit()

        load_providers_from_seed(session)

        refreshed = session.get(ProviderRecordORM, seed_entry["id"])
        assert refreshed is not None
        assert refreshed.name == seed_entry["name"]
        assert (
            refreshed.payload_json["address"]["postal_code"] == seed_entry["address"]["postal_code"]
        )
        assert refreshed.verification_status == "demo"
        assert refreshed.verified_at is None


def test_seeded_provider_catalogue_is_tagged_synthetic_not_verified() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        assert load_providers_from_seed(session) == 27
        seeded = session.query(ProviderRecordORM).all()

    assert len(seeded) == 27
    assert all(provider.verification_status == "demo" for provider in seeded)
    assert all(provider.verified_at is None for provider in seeded)
