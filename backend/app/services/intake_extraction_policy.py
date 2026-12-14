import re
from typing import Any

from app.models.enums import ConversationState
from app.models.intake import IntakeRecord

CONSENT_FIELDS = frozenset(
    {
        "consent_to_store",
        "consent_to_contact",
        "consent_to_share",
    }
)

EARLY_INTAKE_STATES = frozenset(
    {
        ConversationState.GREETING,
        ConversationState.DISCLOSURE_AND_CONSENT,
        ConversationState.UNDERSTAND_REASON_FOR_CALL,
        ConversationState.IDENTIFY_CARE_RECIPIENT,
        ConversationState.ASSESS_CARE_NEEDS,
    }
)

LOCATION_STATES = frozenset(
    {
        ConversationState.COLLECT_LOCATION_REQUIREMENTS,
        *EARLY_INTAKE_STATES,
    }
)

NAME_STATES = frozenset(
    {
        ConversationState.UNDERSTAND_DECISION_PROCESS,
        ConversationState.COLLECT_CALLER_CONTACT,
        ConversationState.CONFIRM_SUMMARY,
    }
)

PHONE_STATES = frozenset(
    {
        ConversationState.COLLECT_CALLER_CONTACT,
        ConversationState.CONFIRM_SUMMARY,
    }
)

BUDGET_STATES = frozenset(
    {
        ConversationState.COLLECT_FINANCIAL_REQUIREMENTS,
        *EARLY_INTAKE_STATES,
    }
)

URGENCY_STATES = frozenset(
    {
        ConversationState.ASSESS_URGENCY_AND_SAFETY,
        *EARLY_INTAKE_STATES,
    }
)

CARE_NOTES_STATES = frozenset(
    {
        ConversationState.UNDERSTAND_REASON_FOR_CALL,
        ConversationState.ASSESS_CARE_NEEDS,
        *EARLY_INTAKE_STATES,
    }
)

DECISION_PROCESS_STATES = frozenset({ConversationState.UNDERSTAND_DECISION_PROCESS})

CALLER_IDENTITY_STATES = frozenset({ConversationState.COLLECT_CALLER_CONTACT})

_BUDGET_SEMANTICS = re.compile(
    r"(?:\b(?:budget|afford|rs|inr|rupees?|lakhs?|lacs?|monthly)\b|₹|/month|per month)",
    re.IGNORECASE,
)

# Indian PIN codes are six ASCII digits and never start with 0.
PIN_CODE_PATTERN = r"\b([1-9][0-9]{5})\b"

# Indian mobile numbers: optional +91 / 91 / 0 prefix, then 10 digits starting 6-9.
INDIAN_PHONE_PATTERN = r"(?:\+?91[-.\s]?|0)?[6-9]\d{4}[-.\s]?\d{5}"

# Demo-covered cities: lowercase alias -> (display city, state)
INDIAN_CITIES: dict[str, tuple[str, str]] = {
    "nashik": ("Nashik", "MH"),
    "nasik": ("Nashik", "MH"),
    "pune": ("Pune", "MH"),
    "mumbai": ("Mumbai", "MH"),
    "thane": ("Thane", "MH"),
    "nagpur": ("Nagpur", "MH"),
    "shirpur": ("Shirpur", "MH"),
    "delhi": ("New Delhi", "DL"),
    "new delhi": ("New Delhi", "DL"),
    "gurugram": ("Gurugram", "HR"),
    "gurgaon": ("Gurugram", "HR"),
    "noida": ("Noida", "UP"),
    "bengaluru": ("Bengaluru", "KA"),
    "bangalore": ("Bengaluru", "KA"),
    "hyderabad": ("Hyderabad", "TS"),
    "chennai": ("Chennai", "TN"),
    "kolkata": ("Kolkata", "WB"),
    "ahmedabad": ("Ahmedabad", "GJ"),
    "jaipur": ("Jaipur", "RJ"),
}


def find_indian_city(text: str) -> tuple[str, str] | None:
    lowered = text.lower()
    for alias in sorted(INDIAN_CITIES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", lowered):
            return INDIAN_CITIES[alias]
    return None


def parse_inr_amounts(text: str) -> list[int]:
    """Extract rupee amounts: 40,000 / 40k / 1.5 lakh / Rs 25000 / ₹60000."""
    cleaned = text.lower().replace(",", "")
    amounts: list[int] = []
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|k|thousand)?\b", cleaned):
        value = float(match.group(1))
        unit = match.group(2) or ""
        if unit.startswith(("lakh", "lac")):
            value *= 100_000
        elif unit in {"k", "thousand"}:
            value *= 1_000
        amounts.append(int(value))
    return amounts


def utterance_has_budget_semantics(text: str) -> bool:
    return bool(_BUDGET_SEMANTICS.search(text))


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list):
        return len(value) == 0
    return False


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


_NON_NAME_WORDS = frozenset(
    {
        "yes",
        "no",
        "yeah",
        "yep",
        "nope",
        "agree",
        "ok",
        "okay",
        "sure",
        "accurate",
        "correct",
        "confirm",
        "confirmed",
        "grandson",
        "granddaughter",
        "grandchild",
        "grandfather",
        "grandmother",
        "patient",
        "son",
        "daughter",
        "father",
        "mother",
        "spouse",
        "wife",
        "husband",
        "caregiver",
        "brother",
        "sister",
    }
)


def looks_like_person_name(text: str) -> bool:
    cleaned = _normalize_whitespace(text)
    if not cleaned or len(cleaned) > 80:
        return False
    if re.search(r"\d{3,}", cleaned):
        return False
    if re.search(r"\b(pin|pincode|street|road|nagar|city|state)\b", cleaned, re.IGNORECASE):
        return False
    lowered = cleaned.lower()
    if re.match(r"^(?:i\s+am|i'm|my\s+|yes\b|no\b|agree\b|accurate\b|correct\b)", lowered):
        return False
    words = [word.strip(".,!?") for word in cleaned.split() if word.strip(".,!?")]
    if not words or len(words) > 5:
        return False
    if any(word.lower() in _NON_NAME_WORDS for word in words):
        return False
    return all(word[0].isalpha() for word in words if word)


def looks_like_location_phrase(text: str) -> bool:
    cleaned = _normalize_whitespace(text)
    lowered = cleaned.lower()
    if re.search(PIN_CODE_PATTERN, cleaned):
        return True
    if find_indian_city(lowered):
        return True
    # Ignore thousands separators in amounts like ₹40,000 or 1,25,000.
    without_amount_commas = re.sub(r"(?<=\d),(?=\d)", "", cleaned)
    if "," in without_amount_commas:
        return True
    return bool(re.search(r"\b[A-Z]{2}\b", without_amount_commas))


def format_phone_display(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"+91 {digits[:5]} {digits[5:]}"
    return phone.strip()


def normalize_caller_relationship(raw: str) -> str:
    lowered = raw.strip().lower()
    mapping = {
        "daughter": "daughter",
        "son": "son",
        "grandson": "grandson",
        "granddaughter": "granddaughter",
        "grandchild": "grandchild",
        "spouse": "spouse",
        "wife": "spouse",
        "husband": "spouse",
        "child": "child",
        "nephew": "nephew",
        "niece": "niece",
        "brother": "brother",
        "sister": "sister",
        "relative": "family member",
        "family member": "family member",
        "caregiver": "caregiver",
        "friend": "friend",
    }
    if lowered in mapping:
        return mapping[lowered]
    if lowered in {"mother", "mom", "father", "dad", "parent", "parents"}:
        return "family member"
    return raw.strip()


def can_apply_patch_field(
    field_key: str,
    *,
    state: ConversationState,
    intake: IntakeRecord,
    new_value: Any,
    explicit_self_identification: bool = False,
) -> bool:
    if field_key in CONSENT_FIELDS:
        return True

    if field_key == "caller_name":
        if _is_empty(new_value):
            return False
        eligible = state in NAME_STATES or state in CALLER_IDENTITY_STATES
        if not eligible:
            return False
        if explicit_self_identification:
            return True
        if _is_empty(intake.caller.name):
            return True
        return state in CALLER_IDENTITY_STATES or state in NAME_STATES

    if field_key == "caller_phone":
        if _is_empty(new_value):
            return False
        if not _is_empty(intake.caller.phone) and state not in PHONE_STATES:
            return False
        return _is_empty(intake.caller.phone) or state in PHONE_STATES

    if field_key == "preferred_city":
        city = str(new_value).strip()
        if not city or city == intake.caller.name:
            return False
        if looks_like_person_name(city) and not looks_like_location_phrase(city):
            return False
        if (
            not _is_empty(intake.location_preferences.preferred_city)
            and state != ConversationState.COLLECT_LOCATION_REQUIREMENTS
        ):
            return False
        return state in LOCATION_STATES

    if field_key == "preferred_state":
        if (
            not _is_empty(intake.location_preferences.preferred_state)
            and state != ConversationState.COLLECT_LOCATION_REQUIREMENTS
        ):
            return False
        return state in LOCATION_STATES

    if field_key == "postal_code":
        if (
            not _is_empty(intake.location_preferences.postal_code)
            and state != ConversationState.COLLECT_LOCATION_REQUIREMENTS
        ):
            return False
        return state in LOCATION_STATES or (
            state in EARLY_INTAKE_STATES and _is_empty(intake.location_preferences.postal_code)
        )

    if field_key == "relationship":
        caller_relationship = intake.caller.relationship_to_care_recipient
        if not _is_empty(caller_relationship) and state not in EARLY_INTAKE_STATES:
            return caller_relationship == "family member" and new_value in {
                "daughter",
                "son",
                "spouse",
                "wife",
                "husband",
                "caregiver",
            }
        return state in EARLY_INTAKE_STATES or _is_empty(caller_relationship)

    if field_key == "care_recipient_role":
        recipient_role = intake.care_recipient.relationship_descriptor
        if not _is_empty(recipient_role) and state not in EARLY_INTAKE_STATES:
            return False
        return state in EARLY_INTAKE_STATES or _is_empty(recipient_role)

    if field_key == "care_recipient_age":
        if intake.care_recipient.age is not None and state not in EARLY_INTAKE_STATES:
            return False
        if state == ConversationState.IDENTIFY_CARE_RECIPIENT:
            return True
        return state in EARLY_INTAKE_STATES

    if field_key == "care_recipient_name":
        if intake.care_recipient.name is not None and state not in EARLY_INTAKE_STATES:
            return False
        return state in EARLY_INTAKE_STATES

    if field_key == "care_notes":
        if not _is_empty(intake.care_needs.notes) and state not in CARE_NOTES_STATES:
            return False
        return state in CARE_NOTES_STATES or _is_empty(intake.care_needs.notes)

    if field_key == "urgency":
        if not _is_empty(intake.timing.urgency) and state not in URGENCY_STATES:
            return False
        return state in URGENCY_STATES or _is_empty(intake.timing.urgency)

    if field_key in {"budget_min", "budget_max"}:
        current = (
            intake.financial.monthly_budget_min
            if field_key == "budget_min"
            else intake.financial.monthly_budget_max
        )
        if not _is_empty(current) and state not in BUDGET_STATES:
            return False
        return state in BUDGET_STATES

    if field_key == "decision_makers":
        return state in DECISION_PROCESS_STATES

    return _is_empty(getattr(intake, field_key, None))


def reconcile_intake_coherence(intake: IntakeRecord) -> None:
    city = intake.location_preferences.preferred_city
    if city and intake.caller.name and city.strip() == intake.caller.name.strip():
        intake.location_preferences.preferred_city = None

    recipient_role = intake.care_recipient.relationship_descriptor
    caller_relationship = intake.caller.relationship_to_care_recipient
    if recipient_role and caller_relationship in {"mother", "father", "mom", "dad"}:
        intake.caller.relationship_to_care_recipient = "family member"
