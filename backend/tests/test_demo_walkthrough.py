import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import clear_settings_cache
from app.db.database import Base
from app.demo.walkthrough import load_demo_script, run_demo_walkthrough
from app.services.intake_summary import build_intake_confirmation_message


@pytest.fixture()
def db_session(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("ENABLE_OLLAMA", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "evaluation")
    clear_settings_cache()

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = session_factory()
    try:
        yield session
        session.commit()
    finally:
        session.close()
        clear_settings_cache()


def test_load_demo_script_has_user_messages() -> None:
    script = load_demo_script()
    assert script["id"] == "pune_daughter_post_stroke_care"
    assert len(script["user_messages"]) >= 8
    assert any("Kothrud" in message and "411038" in message for message in script["user_messages"])
    assert any(chr(0x20B9) + "35,000" in message for message in script["user_messages"])


def test_run_demo_walkthrough_reaches_provider_matches(db_session) -> None:
    result = run_demo_walkthrough(db_session)

    assert result.session_id
    assert result.final_state in {
        "MATCH_PROVIDERS",
        "EXPLAIN_RECOMMENDATIONS",
        "CAPTURE_FOLLOWUP_CONSENT",
        "END_OR_HUMAN_HANDOFF",
    }
    assert 1 <= len(result.matches) <= 3
    assert result.intake.completion_percent() == 100
    assert result.intake.care_recipient.age == 76
    assert result.intake.caller.relationship_to_care_recipient == "daughter"
    assert result.intake.care_needs.overnight_support_needed is True
    assert "overnight support" in build_intake_confirmation_message(result.intake).lower()
    assert result.intake.location_preferences.postal_code == "411038"
    assert result.intake.financial.monthly_budget_max == 35000
    assert "Marathi" in result.intake.preferences.language_preferences
    assert result.intake.consent.consent_to_store_information is True
    assert result.intake.consent.consent_to_contact is True
    assert result.intake.consent.consent_to_share_with_matched_providers is True
    assert result.care_recommendation is not None
    assert result.care_recommendation["primary"] == "home_care"
    assert any(match["postal_code"] == "411038" for match in result.matches)
    assert any(
        match["monthly_min"] <= 35000 <= match["monthly_max"] for match in result.matches
    )


def test_demo_script_file_matches_repo_seed() -> None:
    script_path = Path(__file__).resolve().parents[2] / "data" / "demo_script.json"
    script = json.loads(script_path.read_text())
    assert script["user_messages"][0].lower().startswith("yes")
