from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.agent.care_recommender import recommend_care_types
from app.agent.consent_boundary import (
    FOLLOW_UP_CONTACT_QUESTION,
    PROVIDER_SHARE_QUESTION,
    STORE_INFORMATION_DECLINED_RESPONSE,
    STORE_INFORMATION_QUESTION,
    ConsentClassification,
    ConsentKind,
    consent_kind_for_state,
    consent_prompt_was_issued,
    consent_question_for_kind,
    ensure_consent_gate_state,
    is_consent_collecting_state,
    process_consent_turn,
    should_interpret_as_consent_answer,
)
from app.agent.state_machine import (
    ORDERED_STATES,
    ConversationState,
    advance_state,
    advance_through_satisfied_states,
)
from app.config import get_settings
from app.db.tables import (
    CareRecommendationRecordORM,
    IntakeRecordORM,
    MatchRecordORM,
    MessageRecord,
    ProviderRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    SessionRecord,
)
from app.matching.engine import match_providers
from app.models.enums import ConversationState as ConversationStateEnum
from app.models.intake import ConsentInfo, IntakeRecord, SafetyInfo
from app.services.intake_extraction import (
    apply_decision_makers_from_message,
    extract_state_owned_rules,
    extract_with_ollama,
    extract_with_rules,
)
from app.services.intake_summary import build_intake_confirmation_message
from app.services.provider_loader import list_provider_records
from app.services.response_generation import (
    generate_assistant_reply,
    stream_assistant_reply,
    stream_text_chunks,
)
from app.services.tracking import generate_unique_request_code, generate_unique_tracking_code


@dataclass
class AssistantTurn:
    content: str
    state: str
    intake: IntakeRecord
    matches: list[dict] | None = None
    care_recommendation: dict | None = None


@dataclass
class PreparedTurn:
    session_id: str
    state: str
    intake: IntakeRecord
    conversation_state: ConversationStateEnum
    fallback: str
    history: list[dict[str, str]]
    matches: list[dict] | None = None
    care_recommendation: dict | None = None
    reply_override: str | None = None


STATE_PROMPTS = {
    ConversationState.GREETING: (
        "Thank you for reaching out. I'm Zenkai, a care-navigation assistant. "
        "I can help you understand elder-care options and find providers that may fit."
    ),
    ConversationState.DISCLOSURE_AND_CONSENT: STORE_INFORMATION_QUESTION,
    ConversationState.UNDERSTAND_REASON_FOR_CALL: (
        "Could you tell me what has been happening and what led you to look for care now?"
    ),
    ConversationState.IDENTIFY_CARE_RECIPIENT: ("Who is the care for, and about how old are they?"),
    ConversationState.ASSESS_CARE_NEEDS: (
        "What kinds of help have become difficult — bathing, meals, mobility, or memory?"
    ),
    ConversationState.ASSESS_URGENCY_AND_SAFETY: ("How soon are you hoping care can start?"),
    ConversationState.COLLECT_LOCATION_REQUIREMENTS: (
        "Which city and PIN code should care be near?"
    ),
    ConversationState.COLLECT_FINANCIAL_REQUIREMENTS: (
        "Do you have a monthly budget range in mind, or payment sources we should keep in mind?"
    ),
    ConversationState.COLLECT_PREFERENCES: (
        "Are there any preferences that matter — private room, language, pets, or transportation?"
    ),
    ConversationState.UNDERSTAND_DECISION_PROCESS: (
        "Who else is involved in making this decision?"
    ),
    ConversationState.COLLECT_FOLLOWUP_CONSENT: FOLLOW_UP_CONTACT_QUESTION,
    ConversationState.COLLECT_CALLER_CONTACT: (
        "What is the best phone number to reach you at for care-navigation updates "
        "and provider referral coordination?"
    ),
    ConversationState.CONFIRM_SUMMARY: (
        "Let me make sure I have this right. Does that summary sound accurate?"
    ),  # full text: build_intake_confirmation_message()
    ConversationState.MATCH_PROVIDERS: (
        "Based on what you shared, I found a few providers that may fit. I'll show them next."
    ),
    ConversationState.EXPLAIN_RECOMMENDATIONS: (
        "Here are the strongest matches I found and why each may fit."
    ),
    ConversationState.CAPTURE_FOLLOWUP_CONSENT: PROVIDER_SHARE_QUESTION,
    ConversationState.END_OR_HUMAN_HANDOFF: (
        "Thank you. A care specialist can follow up with the next steps."
    ),
}


def _advance_with_side_effects(
    current_state: ConversationState,
    intake: IntakeRecord,
) -> tuple[ConversationState, bool]:
    state = current_state
    crossed_match = False
    for _ in range(len(ORDERED_STATES)):
        next_state = advance_state(state, intake)
        if next_state == state:
            break
        if (
            next_state == ConversationState.MATCH_PROVIDERS
            and state != ConversationState.MATCH_PROVIDERS
        ):
            crossed_match = True
        state = next_state
    return state, crossed_match


def _populate_provider_matches(
    db: Session,
    session_id: str,
    intake: IntakeRecord,
) -> tuple[list[dict], dict]:
    recommendation = recommend_care_types(intake)
    care_recommendation_data = {
        "primary": recommendation.primary,
        "alternatives": recommendation.alternatives,
        "rationale": recommendation.rationale,
    }
    db.merge(
        CareRecommendationRecordORM(
            session_id=session_id,
            primary_care_type=recommendation.primary,
            alternatives_json=recommendation.alternatives,
            rationale=recommendation.rationale,
        )
    )
    runtime_settings = get_settings()
    providers = list_provider_records(
        db,
        include_demo=runtime_settings.public_demo_mode and not runtime_settings.is_real_deployment,
    )
    active_provider_rows = db.query(ProviderRecordORM).filter_by(is_active=True).all()
    provider_statuses = {row.id: row.verification_status for row in active_provider_rows}
    verified_provider_emails = {}
    for row in active_provider_rows:
        email = (row.contact_json or {}).get("email")
        if row.verification_status == "verified" and isinstance(email, str) and email.strip():
            verified_provider_emails[row.id] = email.strip()
    matches = match_providers(
        intake,
        providers,
        limit=3,
        verification_status_by_id=provider_statuses,
    )
    matches_data = []
    for match in matches:
        match_data = match.model_dump()
        match_data["contact_email"] = verified_provider_emails.get(match.provider_id)
        matches_data.append(match_data)
        db.add(
            MatchRecordORM(
                session_id=session_id,
                provider_id=match.provider_id,
                score=match.score,
                rank=match.rank,
                explanation_json=match_data,
            )
        )
    return matches_data, care_recommendation_data


def create_session(db: Session) -> SessionRecord:
    session = SessionRecord()
    db.add(session)
    db.flush()
    db.add(
        IntakeRecordORM(
            session_id=session.id, structured_json={}, current_state=session.current_state
        )
    )
    greeting = STATE_PROMPTS[ConversationState.GREETING]
    db.add(MessageRecord(session_id=session.id, role="assistant", content=greeting))
    db.flush()
    return session


def create_resumed_session(db: Session, intake: IntakeRecord) -> SessionRecord:
    from app.models.enums import ConversationState

    intake.consent = ConsentInfo()
    intake.safety = SafetyInfo()
    initial_state = ConversationState.DISCLOSURE_AND_CONSENT.value
    session = SessionRecord(current_state=initial_state)
    db.add(session)
    db.flush()
    db.add(
        IntakeRecordORM(
            session_id=session.id,
            structured_json=intake.model_dump(mode="json"),
            completion_percent=intake.completion_percent(),
            current_state=initial_state,
        )
    )
    db.add(
        MessageRecord(
            session_id=session.id,
            role="assistant",
            content=(
                "Welcome back. Your saved care profile is ready for this visit. "
                "I will ask you to confirm the details before matching, and will ask "
                "again before sharing anything with a provider. May I use it to continue?"
            ),
        )
    )
    db.flush()
    return session


def get_session(db: Session, session_id: str) -> SessionRecord | None:
    return db.get(SessionRecord, session_id)


def process_user_message(
    db: Session,
    session_id: str,
    content: str,
    *,
    scripted_reply: bool = False,
) -> AssistantTurn:
    prepared = prepare_user_message_turn(
        db,
        session_id,
        content,
        rules_only_extraction=scripted_reply,
    )
    reply = _generate_reply(prepared, scripted_reply=scripted_reply)
    return complete_user_message_turn(db, prepared, reply)


def prepare_user_message_turn(
    db: Session,
    session_id: str,
    content: str,
    *,
    rules_only_extraction: bool = False,
) -> PreparedTurn:
    session = db.get(SessionRecord, session_id)
    if session is None:
        raise ValueError("Session not found")

    intake_orm = session.intake
    if intake_orm is None:
        intake_orm = IntakeRecordORM(session_id=session_id, structured_json={})
        db.add(intake_orm)
        db.flush()

    intake = IntakeRecord.model_validate(intake_orm.structured_json)
    current_state = ConversationStateEnum(session.current_state)
    if current_state == ConversationStateEnum.GREETING:
        session.current_state = ConversationStateEnum.DISCLOSURE_AND_CONSENT.value
        intake_orm.current_state = session.current_state
        current_state = ConversationStateEnum.DISCLOSURE_AND_CONSENT

    storage_consent_pending = (
        current_state == ConversationStateEnum.DISCLOSURE_AND_CONSENT
        and intake.consent.consent_to_store_information is not True
    )
    started_in_consent_state = consent_kind_for_state(current_state) is not None
    consent_outcome = None
    entered_follow_up_consent_gate = False
    history = _message_history(session)

    if started_in_consent_state:
        consent_kind = consent_kind_for_state(current_state)
        assert consent_kind is not None
        if should_interpret_as_consent_answer(content, consent_kind, history):
            consent_outcome = process_consent_turn(intake, content, consent_kind)
            if (
                current_state == ConversationStateEnum.DISCLOSURE_AND_CONSENT
                and intake.consent.consent_to_store_information is False
            ):
                intake = IntakeRecord(consent=ConsentInfo(consent_to_store_information=False))
        elif (
            current_state == ConversationStateEnum.DISCLOSURE_AND_CONSENT
            and intake.consent.consent_to_store_information is not True
        ):
            if consent_prompt_was_issued(history, ConsentKind.STORE_INFORMATION):
                consent_outcome = process_consent_turn(
                    intake,
                    content,
                    ConsentKind.STORE_INFORMATION,
                )
        else:
            _extract_intake_fields(
                intake,
                content,
                current_state,
                history,
                rules_only=rules_only_extraction,
            )
    else:
        _extract_intake_fields(
            intake,
            content,
            current_state,
            history,
            rules_only=rules_only_extraction,
        )
        if current_state == ConversationStateEnum.COLLECT_FINANCIAL_REQUIREMENTS:
            intake.financial.budget_discussed = True
        gated_state = ensure_consent_gate_state(current_state, intake)
        if gated_state != current_state:
            current_state = ConversationStateEnum(gated_state.value)
            session.current_state = current_state.value
            intake_orm.current_state = current_state.value
            entered_follow_up_consent_gate = True

    if not storage_consent_pending or intake.consent.consent_to_store_information is True:
        db.add(MessageRecord(session_id=session_id, role="user", content=content))

    crossed_match = False
    next_state = advance_through_satisfied_states(current_state, intake)
    crossed_match = (
        next_state == ConversationState.MATCH_PROVIDERS
        and current_state != ConversationState.MATCH_PROVIDERS
    )
    if not started_in_consent_state and not entered_follow_up_consent_gate:
        next_state = ensure_consent_gate_state(next_state, intake)
    if next_state != current_state:
        session.current_state = next_state.value
        intake_orm.current_state = next_state.value
        if current_state == ConversationStateEnum.COLLECT_FINANCIAL_REQUIREMENTS:
            apply_decision_makers_from_message(
                intake,
                content,
                ConversationState.UNDERSTAND_DECISION_PROCESS,
            )

    intake_orm.structured_json = intake.model_dump()
    intake_orm.completion_percent = intake.completion_percent()

    entered_confirm_summary = (
        next_state == ConversationState.CONFIRM_SUMMARY
        and current_state != ConversationState.CONFIRM_SUMMARY
    )
    at_confirm_summary = (
        ConversationStateEnum(session.current_state) == ConversationStateEnum.CONFIRM_SUMMARY
    )

    fallback = STATE_PROMPTS.get(
        ConversationStateEnum(session.current_state), "Thank you for sharing that."
    )
    if (
        ConversationStateEnum(session.current_state) == ConversationStateEnum.COLLECT_CALLER_CONTACT
        and not intake.caller.name
    ):
        fallback = "May I have your name for care-navigation and referral coordination?"
    if entered_confirm_summary or at_confirm_summary:
        missing = intake.missing_required_fields()
        if at_confirm_summary and not entered_confirm_summary and missing:
            missing_labels = {
                "caller.name": "your full name",
                "caller.phone": "your contact phone number",
                "caller.relationship_to_care_recipient": (
                    "your relationship to the care recipient "
                    "(for example, son, daughter, or grandson)"
                ),
                "care_recipient.age": "the care recipient's age",
                "location_preferences.postal_code": "your city or 6-digit PIN code",
                "care_needs": "what type of care is needed",
                "timing.urgency": "how soon care is needed",
                "financial.monthly_budget_max": "your monthly budget",
                "consent.consent_to_contact": "your consent to follow up",
            }
            needed = ", ".join(missing_labels.get(field, field) for field in missing)
            fallback = f"Before I can match providers, I still need {needed}. Could you share that?"
        else:
            fallback = build_intake_confirmation_message(intake)

    care_recommendation_data = None
    matches_data = None
    reply_override = None
    if crossed_match:
        matches_data, care_recommendation_data = _populate_provider_matches(
            db,
            session_id,
            intake,
        )
        reply_override = (
            f"I recommend exploring {care_recommendation_data['primary'].replace('_', ' ')} first. "
            f"I found {len(matches_data)} provider options that may fit."
        )

    if entered_follow_up_consent_gate and reply_override is None:
        reply_override = FOLLOW_UP_CONTACT_QUESTION

    if consent_outcome is not None and reply_override is None:
        if consent_outcome.consent_resolved:
            if (
                consent_outcome.classification == ConsentClassification.NEGATIVE
                and started_in_consent_state
                and current_state == ConversationStateEnum.DISCLOSURE_AND_CONSENT
            ):
                reply_override = STORE_INFORMATION_DECLINED_RESPONSE
            else:
                reply_override = fallback
        else:
            reply_override = consent_outcome.scripted_reply

    if (
        is_consent_collecting_state(ConversationStateEnum(session.current_state))
        and reply_override is None
        and not entered_follow_up_consent_gate
    ):
        kind = consent_kind_for_state(ConversationStateEnum(session.current_state))
        if kind is not None:
            reply_override = consent_question_for_kind(kind)

    if (
        entered_confirm_summary or (at_confirm_summary and not crossed_match)
    ) and reply_override is None:
        reply_override = fallback

    return PreparedTurn(
        session_id=session_id,
        state=session.current_state,
        intake=intake,
        conversation_state=ConversationStateEnum(session.current_state),
        fallback=fallback,
        history=_message_history(session),
        matches=matches_data,
        care_recommendation=care_recommendation_data,
        reply_override=reply_override,
    )


def _uses_scripted_reply(prepared: PreparedTurn) -> bool:
    if is_consent_collecting_state(prepared.conversation_state):
        return True
    return prepared.conversation_state == ConversationStateEnum.COLLECT_CALLER_CONTACT


def _generate_reply(prepared: PreparedTurn, *, scripted_reply: bool = False) -> str:
    if prepared.reply_override is not None:
        return prepared.reply_override
    if _uses_scripted_reply(prepared):
        return prepared.fallback
    return generate_assistant_reply(
        intake=prepared.intake,
        state=prepared.conversation_state,
        history=prepared.history,
        fallback=prepared.fallback,
        scripted_only=scripted_reply,
    )


def complete_user_message_turn(
    db: Session,
    prepared: PreparedTurn,
    reply: str,
) -> AssistantTurn:
    db.add(
        MessageRecord(
            session_id=prepared.session_id,
            role="assistant",
            content=reply,
        )
    )
    db.flush()
    return AssistantTurn(
        content=reply,
        state=prepared.state,
        intake=prepared.intake,
        matches=prepared.matches,
        care_recommendation=prepared.care_recommendation,
    )


def stream_user_message_tokens(prepared: PreparedTurn) -> Iterator[str]:
    if prepared.reply_override is not None:
        yield from stream_text_chunks(prepared.reply_override)
        return
    if _uses_scripted_reply(prepared):
        yield from stream_text_chunks(prepared.fallback)
        return
    yield from stream_assistant_reply(
        intake=prepared.intake,
        state=prepared.conversation_state,
        history=prepared.history,
        fallback=prepared.fallback,
    )


def _message_history(session: SessionRecord) -> list[dict[str, str]]:
    return [
        {"role": message.role, "content": message.content}
        for message in sorted(session.messages, key=lambda item: item.created_at)
    ]


def _extract_intake_fields(
    intake: IntakeRecord,
    content: str,
    state: ConversationStateEnum,
    history: list[dict[str, str]],
    *,
    rules_only: bool = False,
    skip_consent_fields: bool = False,
) -> None:
    if rules_only:
        extract_with_rules(intake, content, state, skip_consent_fields=skip_consent_fields)
        return

    settings = get_settings()
    if settings.enable_ollama:
        signals = extract_with_ollama(
            intake,
            content,
            state,
            history,
            skip_consent_fields=skip_consent_fields,
        )
        if signals is not None:
            return
    extract_state_owned_rules(
        intake,
        content,
        state,
        skip_consent_fields=skip_consent_fields,
    )


def select_provider(
    db: Session,
    session_id: str,
    provider_id: str,
    *,
    allow_demo: bool,
) -> dict:
    session = db.get(SessionRecord, session_id)
    if session is None:
        raise ValueError("Session not found")
    match = (
        db.query(MatchRecordORM)
        .filter_by(session_id=session_id, provider_id=provider_id)
        .one_or_none()
    )
    if match is None:
        raise ValueError("Provider is not among this session's matches")
    provider = db.get(ProviderRecordORM, provider_id)
    if (
        provider is None
        or not provider.is_active
        or (
            provider.verification_status != "verified"
            and not (allow_demo and provider.verification_status == "demo")
        )
    ):
        raise ValueError("Provider is not currently eligible for referral")

    intake = IntakeRecord.model_validate(session.intake.structured_json if session.intake else {})
    referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one_or_none()
    if referral is None:
        referral = ReferralRecordORM(
            session_id=session_id,
            tracking_code=generate_unique_tracking_code(db),
        )
        db.add(referral)
    elif not referral.tracking_code:
        referral.tracking_code = generate_unique_tracking_code(db)
    referral.provider_id = provider_id
    referral.status = "awaiting_confirmation"
    referral.validation_snapshot = intake.model_dump(mode="json")
    db.flush()
    return {
        "session_id": session_id,
        "provider_id": provider_id,
        "status": referral.status,
    }


def confirm_referral(
    db: Session,
    session_id: str,
    *,
    share_consent: bool,
    send_directly: bool = False,
    contact_verified: bool,
    is_production: bool,
    is_demo: bool,
    family_subject: str | None,
    require_contact_verification: bool | None = None,
) -> dict:
    session = db.get(SessionRecord, session_id)
    if session is None:
        raise ValueError("Session not found")
    intake = IntakeRecord.model_validate(session.intake.structured_json if session.intake else {})
    if intake.consent.consent_to_contact is not True:
        raise ValueError("Consent to contact is required")
    if intake.consent.consent_to_store_information is not True:
        raise ValueError("Consent to store information is required")
    if not share_consent:
        raise ValueError("Consent to share information with this provider is required")
    must_verify_phone = (
        is_production if require_contact_verification is None else require_contact_verification
    )
    if must_verify_phone and not contact_verified:
        raise ValueError("Verify the contact phone before submitting a referral")

    referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one_or_none()
    if referral is None:
        raise ValueError("No provider selected")
    if not referral.tracking_code:
        referral.tracking_code = generate_unique_tracking_code(db)
    provider = db.get(ProviderRecordORM, referral.provider_id)
    if (
        provider is None
        or not provider.is_active
        or (
            provider.verification_status != "verified"
            and not (not is_production and provider.verification_status == "demo")
        )
    ):
        raise ValueError("The selected provider is no longer available for referral")

    now = datetime.now(UTC)
    intake.consent.consent_to_share_with_matched_providers = True
    if session.intake is not None:
        session.intake.structured_json = intake.model_dump(mode="json")
    referral.validation_snapshot = intake.model_dump(mode="json")
    referral.share_consent_at = now
    real_referral_allowed = not is_demo and (
        is_production or provider.verification_status == "verified"
    )
    if real_referral_allowed and not referral.request_code:
        referral.request_code = generate_unique_request_code(db)
    if contact_verified:
        referral.contact_verified_at = session.phone_verified_at or now
    elif real_referral_allowed and not must_verify_phone:
        referral.contact_verified_at = now
    else:
        referral.contact_verified_at = None
    from_status = referral.status
    if from_status != "awaiting_confirmation":
        raise ValueError("The referral is no longer awaiting confirmation")
    if not real_referral_allowed:
        # Demo mode: mark as completed with simulated status
        referral.status = "mock_complete"
        session.status = "completed"
        # In demo mode, still add an event record for tracking
        db.add(
            ReferralEventRecordORM(
                referral_id=referral.id,
                event="family_submitted_demo",
                from_status=from_status,
                to_status=referral.status,
                actor_type="family",
                actor_id=session_id,
                notes=(
                    "Family consented to share the care summary and verified contact "
                    "details in demo mode."
                ),
                metadata_json={"share_consent": True, "contact_verified": True},
            )
        )
    elif send_directly:
        referral.family_auth0_subject = family_subject
        referral.status = "pending_provider_response"
        session.status = referral.status
        db.add(
            ReferralEventRecordORM(
                referral_id=referral.id,
                event="family_submitted_directly",
                from_status=from_status,
                to_status=referral.status,
                actor_type="family",
                actor_id=session_id,
                notes=(
                    "Family consented to share the care summary and verified contact "
                    "details directly with the selected provider."
                ),
                metadata_json={"share_consent": True, "contact_verified": True},
            )
        )
    else:
        # Production mode: preserve staff coordination as the default path.
        referral.family_auth0_subject = family_subject
        referral.status = "pending_operator_review"
        session.status = referral.status
        db.add(
            ReferralEventRecordORM(
                referral_id=referral.id,
                event="family_submitted",
                from_status=from_status,
                to_status=referral.status,
                actor_type="family",
                actor_id=session_id,
                notes="Family consented to share the care summary and verified contact details.",
                metadata_json={"share_consent": True, "contact_verified": True},
            )
        )
    db.flush()
    return {
        "session_id": session_id,
        "reference_id": referral.id,
        "tracking_code": referral.tracking_code,
        "provider_id": referral.provider_id,
        "status": referral.status,
    }
