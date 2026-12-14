import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent.state_machine import ConversationState
from app.config import clear_settings_cache
from app.db.database import Base
from app.db.tables import SessionRecord
from app.models.enums import ConversationState as ConversationStateEnum
from app.models.intake import IntakeRecord
from app.services.conversation import create_session, process_user_message
from app.services.intake_summary import SUMMARY_CONFIRMATION_QUESTION
from app.services.provider_loader import load_providers_from_seed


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
    finally:
        session.close()
        clear_settings_cache()


def _qualified_intake() -> IntakeRecord:
    return IntakeRecord.model_validate(
        {
            "caller": {
                "name": "Aarav Kulkarni",
                "phone": "98765 43210",
                "relationship_to_care_recipient": "daughter",
            },
            "care_recipient": {"age": 82},
            "location_preferences": {"postal_code": "422005", "preferred_city": "Nashik"},
            "care_needs": {"notes": "help around the house"},
            "timing": {"urgency": "within_30_days"},
            "financial": {"monthly_budget_max": 55000},
            "consent": {
                "consent_to_store_information": True,
                "consent_to_contact": True,
            },
        }
    )


def test_entering_confirm_summary_includes_persisted_intake_summary(db_session) -> None:
    session = create_session(db_session)
    load_providers_from_seed(db_session)
    db_session.flush()

    record = db_session.get(SessionRecord, session.id)
    assert record is not None
    record.current_state = ConversationStateEnum.COLLECT_CALLER_CONTACT.value
    intake = _qualified_intake()
    intake.caller.phone = None
    assert record.intake is not None
    record.intake.structured_json = intake.model_dump()
    db_session.flush()

    turn = process_user_message(db_session, session.id, "98765 43210")

    assert turn.state == ConversationState.CONFIRM_SUMMARY.value
    assert SUMMARY_CONFIRMATION_QUESTION in turn.content
    assert "422005" in turn.content
    assert "help around the house" in turn.content
    assert "98765 43210" in turn.content


def test_confirm_summary_yes_advances_to_matching(db_session) -> None:
    session = create_session(db_session)
    load_providers_from_seed(db_session)
    db_session.flush()

    record = db_session.get(SessionRecord, session.id)
    assert record is not None
    record.current_state = ConversationState.CONFIRM_SUMMARY.value
    assert record.intake is not None
    record.intake.structured_json = _qualified_intake().model_dump()
    db_session.flush()

    turn = process_user_message(db_session, session.id, "Yes, that sounds accurate.")

    assert turn.state == ConversationState.MATCH_PROVIDERS.value


def test_grandson_and_agree_replies_do_not_overwrite_name_or_loop(db_session) -> None:
    session = create_session(db_session)
    load_providers_from_seed(db_session)
    db_session.flush()

    record = db_session.get(SessionRecord, session.id)
    assert record is not None
    record.current_state = ConversationStateEnum.COLLECT_CALLER_CONTACT.value
    intake = _qualified_intake()
    intake.caller.name = None
    intake.caller.relationship_to_care_recipient = None
    assert record.intake is not None
    record.intake.structured_json = intake.model_dump()
    db_session.flush()

    rel_turn = process_user_message(db_session, session.id, "i am grandson of patient")
    assert rel_turn.intake.caller.relationship_to_care_recipient == "grandson"
    assert rel_turn.intake.caller.name is None
    assert rel_turn.state == ConversationState.CONFIRM_SUMMARY.value

    missing_turn = process_user_message(db_session, session.id, "yes it is accurate")
    assert missing_turn.state == ConversationState.CONFIRM_SUMMARY.value
    assert "name" in missing_turn.content.lower()
    assert missing_turn.intake.caller.name is None

    name_turn = process_user_message(db_session, session.id, "Rohan Patil")
    assert name_turn.intake.caller.name == "Rohan Patil"
    assert name_turn.state == ConversationState.MATCH_PROVIDERS.value
    assert name_turn.matches is not None
    assert len(name_turn.matches) > 0

    confirm_turn = process_user_message(db_session, session.id, "agree")
    assert confirm_turn.intake.caller.name == "Rohan Patil"
    assert confirm_turn.state == ConversationState.EXPLAIN_RECOMMENDATIONS.value


def test_confirm_summary_agree_advances_without_overwriting_name(db_session) -> None:
    session = create_session(db_session)
    load_providers_from_seed(db_session)
    db_session.flush()

    record = db_session.get(SessionRecord, session.id)
    assert record is not None
    record.current_state = ConversationStateEnum.CONFIRM_SUMMARY.value
    assert record.intake is not None
    record.intake.structured_json = _qualified_intake().model_dump()
    db_session.flush()

    turn = process_user_message(db_session, session.id, "agree")
    assert turn.intake.caller.name == "Aarav Kulkarni"
    assert turn.state == ConversationState.MATCH_PROVIDERS.value
    assert turn.matches is not None
    assert len(turn.matches) > 0
    assert turn.matches is not None
    assert len(turn.matches) > 0
