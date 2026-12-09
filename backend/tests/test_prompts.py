from app.agent.prompts import EXTRACTION_PROMPT, SYSTEM_PROMPT, missing_fields_for_reply
from app.models.enums import ConversationState
from app.models.intake import IntakeRecord


def test_missing_fields_for_reply_hides_phone_until_contact_stage() -> None:
    intake = IntakeRecord.model_validate({"caller": {"name": "Priya Deshmukh"}})
    early = missing_fields_for_reply(
        ConversationState.UNDERSTAND_REASON_FOR_CALL.value,
        intake,
    )
    assert "caller.phone" not in early
    assert "caller.name" not in early

    contact = missing_fields_for_reply(
        ConversationState.COLLECT_CALLER_CONTACT.value,
        intake,
    )
    assert "caller.phone" in contact


def test_extraction_prompt_requires_indian_pin_codes_and_rupee_budgets() -> None:
    assert "[1-9][0-9]{5}" in EXTRACTION_PROMPT
    assert "₹" in EXTRACTION_PROMPT
    assert "Indian rupees" in SYSTEM_PROMPT
