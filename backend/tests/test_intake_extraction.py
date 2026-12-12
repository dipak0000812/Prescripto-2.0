from app.models.enums import ConversationState
from app.models.intake import IntakeRecord
from app.services.intake_extraction import apply_extraction_patch, extract_with_rules


def test_apply_extraction_patch_updates_nested_fields() -> None:
    intake = IntakeRecord()
    apply_extraction_patch(
        intake,
        {
            "relationship": "daughter",
            "care_recipient_age": 82,
            "postal_code": "422005",
            "budget_max": 60000,
            "consent_to_contact": True,
        },
        state=ConversationState.DISCLOSURE_AND_CONSENT,
    )
    apply_extraction_patch(
        intake,
        {
            "caller_name": "Priya Deshmukh",
            "caller_phone": "98765 43210",
        },
        state=ConversationState.COLLECT_CALLER_CONTACT,
    )
    assert intake.caller.name == "Priya Deshmukh"
    assert intake.caller.phone == "98765 43210"
    assert intake.care_recipient.age == 82
    assert intake.location_preferences.postal_code == "422005"
    assert intake.financial.monthly_budget_max == 60000
    assert intake.consent.consent_to_contact is True


def test_extract_with_rules_captures_consent() -> None:
    intake = IntakeRecord()
    extract_with_rules(
        intake,
        "Yes, you may store my information.",
        ConversationState.DISCLOSURE_AND_CONSENT,
    )
    assert intake.consent.consent_to_store_information is True


def test_extract_with_rules_captures_caller_identity() -> None:
    intake = IntakeRecord()
    intake.consent.consent_to_store_information = True
    extract_with_rules(
        intake,
        "My name is Priya Deshmukh. I'm his daughter.",
        ConversationState.UNDERSTAND_DECISION_PROCESS,
    )
    assert intake.caller.name == "Priya Deshmukh"
    assert intake.caller.relationship_to_care_recipient == "daughter"
    extract_with_rules(
        intake,
        "Please call me at 98765 43210.",
        ConversationState.COLLECT_CALLER_CONTACT,
    )
    assert intake.caller.phone == "98765 43210"


def test_explicit_caller_relationship_refines_generic_family_member() -> None:
    intake = IntakeRecord()
    extract_with_rules(
        intake,
        "My father needs home care.",
        ConversationState.ASSESS_CARE_NEEDS,
    )
    assert intake.caller.relationship_to_care_recipient == "family member"

    extract_with_rules(
        intake,
        "I'm his daughter and primary decision-maker.",
        ConversationState.COLLECT_CALLER_CONTACT,
    )
    assert intake.caller.relationship_to_care_recipient == "daughter"


def test_extract_with_rules_captures_demo_intake() -> None:
    intake = IntakeRecord()
    demo_message = (
        "My father is 82 in Nashik 422005 and needs memory and bathing help "
        "within 30 days. Budget 40000 to 60000."
    )
    extract_with_rules(
        intake,
        demo_message,
        ConversationState.DISCLOSURE_AND_CONSENT,
    )
    assert intake.care_recipient.age == 82
    assert intake.location_preferences.postal_code == "422005"
    assert intake.financial.monthly_budget_max == 60000


def test_extracts_indian_pin_and_rupee_budget_without_accepting_partial_pin() -> None:
    intake = IntakeRecord()
    extract_with_rules(
        intake,
        "Kothrud, Pune 411038. Our monthly budget is ₹35,000.",
        ConversationState.COLLECT_LOCATION_REQUIREMENTS,
    )

    assert intake.location_preferences.postal_code == "411038"
    assert intake.location_preferences.preferred_city == "Pune"
    extract_with_rules(
        intake,
        "Our monthly budget is ₹35,000.",
        ConversationState.COLLECT_FINANCIAL_REQUIREMENTS,
    )
    assert intake.financial.monthly_budget_max == 35000

    invalid_intake = IntakeRecord()
    extract_with_rules(
        invalid_intake,
        "Pune 011038 and 4110387 are not valid PIN codes.",
        ConversationState.COLLECT_LOCATION_REQUIREMENTS,
    )
    assert invalid_intake.location_preferences.postal_code is None
