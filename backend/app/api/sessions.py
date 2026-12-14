import json
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.schemas import (
    ConfirmReferralRequest,
    ContactVerificationCodeRequest,
    CreateSessionResponse,
    SelectProviderRequest,
    SendMessageRequest,
    SendMessageResponse,
    SessionDetailResponse,
)
from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import (
    CareRecommendationRecordORM,
    MatchRecordORM,
    MessageRecord,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ReferralRecordORM,
    SessionRecord,
)
from app.models.intake import IntakeRecord
from app.security.auth0 import AuthPrincipal, get_family_request_principal
from app.security.session_access import (
    issue_session_access,
    require_session_access,
    set_session_access_cookie,
)
from app.services.contact_verification import (
    ContactVerificationUnavailable,
    check_verification_code,
    normalize_indian_phone,
    send_verification_code,
)
from app.services.conversation import (
    complete_user_message_turn,
    confirm_referral,
    create_session,
    get_session,
    prepare_user_message_turn,
    process_user_message,
    select_provider,
    stream_user_message_tokens,
)
from app.services.demo_limits import enforce_demo_session_message_cap
from app.services.events import event_broker, publish_admin_event
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    notify_provider_of_new_request,
    notify_staff_of_referral,
)
from app.services.provider_loader import load_providers_from_seed
from app.services.response_generation import finalize_assistant_reply

router = APIRouter(prefix="/sessions", tags=["sessions"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionAccessDep = Annotated[SessionRecord, Depends(require_session_access)]
FamilyRequestPrincipalDep = Annotated[
    AuthPrincipal | None,
    Depends(get_family_request_principal),
]


@router.post("", response_model=CreateSessionResponse)
def start_session(
    db: DbSession,
    response: Response,
    settings: SettingsDep,
) -> CreateSessionResponse:
    if settings.should_seed_demo_providers:
        load_providers_from_seed(db)
    session = create_session(db)
    access_token, _ = issue_session_access(session, settings=settings)
    set_session_access_cookie(
        response,
        session_id=session.id,
        token=access_token,
        settings=settings,
    )
    greeting = db.query(MessageRecord).filter_by(session_id=session.id, role="assistant").first()
    return CreateSessionResponse(
        session_id=session.id,
        state=session.current_state,
        greeting=greeting.content if greeting else "",
    )


@router.get("/{session_id}", response_model=SessionDetailResponse)
def read_session(
    session_id: str,
    db: DbSession,
    settings: SettingsDep,
    _session_access: SessionAccessDep,
) -> SessionDetailResponse:
    session = get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    intake = IntakeRecord.model_validate(session.intake.structured_json if session.intake else {})
    messages = [
        {
            "role": message.role,
            "content": message.content,
            "created_at": message.created_at.isoformat(),
        }
        for message in sorted(session.messages, key=lambda item: item.created_at)
    ]
    matches = [
        row.explanation_json
        for row in db.query(MatchRecordORM)
        .filter_by(session_id=session_id)
        .order_by(MatchRecordORM.rank)
    ]
    recommendation = (
        db.query(CareRecommendationRecordORM).filter_by(session_id=session_id).one_or_none()
    )
    referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one_or_none()

    return SessionDetailResponse(
        session_id=session.id,
        state=session.current_state,
        status=session.status,
        intake=intake,
        completion_percent=intake.completion_percent(),
        missing_fields=intake.missing_required_fields(),
        messages=messages,
        matches=matches,
        care_recommendation=(
            {
                "primary": recommendation.primary_care_type,
                "alternatives": recommendation.alternatives_json,
                "rationale": recommendation.rationale,
            }
            if recommendation
            else None
        ),
        referral=(
            {
                "reference_id": referral.id,
                "tracking_code": referral.tracking_code,
                "provider_id": referral.provider_id,
                "status": referral.status,
            }
            if referral
            else None
        ),
        contact_verified=session.phone_verified_at is not None,
        requires_phone_verification=settings.phone_verification_required,
    )


@router.post("/{session_id}/messages", response_model=SendMessageResponse)
def send_message(
    session_id: str,
    payload: SendMessageRequest,
    db: DbSession,
    settings: SettingsDep,
    _session_access: SessionAccessDep,
) -> SendMessageResponse:
    enforce_demo_session_message_cap(db, session_id, settings)
    try:
        turn = process_user_message(db, session_id, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return SendMessageResponse(
        content=turn.content,
        state=turn.state,
        intake=turn.intake,
        matches=turn.matches,
        care_recommendation=turn.care_recommendation,
    )


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post("/{session_id}/messages/stream")
def stream_message(
    session_id: str,
    payload: SendMessageRequest,
    db: DbSession,
    settings: SettingsDep,
    _session_access: SessionAccessDep,
) -> StreamingResponse:
    enforce_demo_session_message_cap(db, session_id, settings)
    try:
        prepared = prepare_user_message_turn(db, session_id, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    def event_stream():
        chunks: list[str] = []
        try:
            for token in stream_user_message_tokens(prepared):
                chunks.append(token)
                yield _sse_event("token", {"text": token})
            reply = finalize_assistant_reply(
                "".join(chunks),
                state=prepared.conversation_state,
                fallback=prepared.fallback,
            )
            turn = complete_user_message_turn(db, prepared, reply)
            yield _sse_event(
                "done",
                {
                    "content": turn.content,
                    "state": turn.state,
                    "intake": turn.intake.model_dump(),
                    "matches": turn.matches,
                    "care_recommendation": turn.care_recommendation,
                },
            )
        except Exception as exc:
            yield _sse_event("error", {"detail": str(exc)})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/{session_id}/select-provider")
def choose_provider(
    session_id: str,
    payload: SelectProviderRequest,
    db: DbSession,
    settings: SettingsDep,
    _session_access: SessionAccessDep,
) -> dict:
    try:
        return select_provider(
            db,
            session_id,
            payload.provider_id,
            allow_demo=not settings.is_real_deployment,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{session_id}/contact-verification/start")
def start_contact_verification(
    session_id: str,
    db: DbSession,
    settings: SettingsDep,
    session: SessionAccessDep,
) -> dict:
    if settings.public_demo_mode:
        raise HTTPException(status_code=403, detail="Phone verification is disabled in demo mode")
    if session.phone_verified_at is not None:
        return {"sent": False, "verified": True}
    if not settings.twilio_verification_configured:
        raise HTTPException(status_code=503, detail="Phone verification is not configured")
    if session.phone_verification_sent_count >= 3:
        raise HTTPException(status_code=429, detail="Verification SMS limit reached")

    now = datetime.now(UTC)
    last_sent_at = session.phone_verification_last_sent_at
    if last_sent_at is not None:
        if last_sent_at.tzinfo is None:
            last_sent_at = last_sent_at.replace(tzinfo=UTC)
        seconds_since_last_send = (now - last_sent_at).total_seconds()
        if seconds_since_last_send < 60:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Wait {int(60 - seconds_since_last_send)} seconds before requesting "
                    "another code"
                ),
            )

    intake = IntakeRecord.model_validate(session.intake.structured_json if session.intake else {})
    if intake.consent.consent_to_contact is not True:
        raise HTTPException(status_code=400, detail="Consent to contact is required")
    if intake.consent.consent_to_store_information is not True:
        raise HTTPException(status_code=400, detail="Consent to store information is required")
    phone = normalize_indian_phone(intake.caller.phone or "")
    if phone is None:
        raise HTTPException(status_code=400, detail="Add a valid Indian mobile number first")
    try:
        send_verification_code(phone, settings=settings)
    except ContactVerificationUnavailable as exc:
        raise HTTPException(
            status_code=502,
            detail="The verification service is temporarily unavailable",
        ) from exc

    session.phone_verification_last_sent_at = now
    session.phone_verification_sent_count += 1
    session.phone_verification_attempt_count = 0
    db.flush()
    return {
        "sent": True,
        "verified": False,
        "masked_phone": f"******{phone[-4:]}",
        "retry_after_seconds": 60,
    }


@router.post("/{session_id}/contact-verification/check")
def check_contact_verification(
    session_id: str,
    payload: ContactVerificationCodeRequest,
    db: DbSession,
    settings: SettingsDep,
    session: SessionAccessDep,
) -> dict:
    if settings.public_demo_mode:
        raise HTTPException(status_code=403, detail="Phone verification is disabled in demo mode")
    if session.phone_verified_at is not None:
        return {"verified": True}
    if not settings.twilio_verification_configured:
        raise HTTPException(status_code=503, detail="Phone verification is not configured")
    if session.phone_verification_sent_count == 0:
        raise HTTPException(status_code=400, detail="Request a verification code first")
    if session.phone_verification_attempt_count >= 5:
        raise HTTPException(status_code=429, detail="Verification attempt limit reached")

    intake = IntakeRecord.model_validate(session.intake.structured_json if session.intake else {})
    phone = normalize_indian_phone(intake.caller.phone or "")
    if phone is None:
        raise HTTPException(status_code=400, detail="Add a valid Indian mobile number first")
    try:
        verified = check_verification_code(phone, payload.code, settings=settings)
    except ContactVerificationUnavailable as exc:
        raise HTTPException(
            status_code=502,
            detail="The verification service is temporarily unavailable",
        ) from exc

    session.phone_verification_attempt_count += 1
    if verified:
        session.phone_verified_at = datetime.now(UTC)
    db.flush()
    return {
        "verified": verified,
        "attempts_remaining": max(0, 5 - session.phone_verification_attempt_count),
    }


@router.post("/{session_id}/confirm-referral")
def submit_referral(
    session_id: str,
    payload: ConfirmReferralRequest,
    db: DbSession,
    settings: SettingsDep,
    session: SessionAccessDep,
    family_principal: FamilyRequestPrincipalDep,
) -> dict:
    is_production = settings.is_real_deployment
    provider_application = None
    selected_referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one_or_none()
    selected_provider = (
        db.get(ProviderRecordORM, selected_referral.provider_id)
        if selected_referral is not None
        else None
    )
    real_direct_referral = (
        payload.send_directly
        and not settings.public_demo_mode
        and selected_provider is not None
        and (is_production or selected_provider.verification_status == "verified")
    )
    if real_direct_referral:
        if selected_referral is None:
            raise HTTPException(status_code=400, detail="No provider selected")
        provider_application = (
            db.query(ProviderApplicationRecordORM)
            .filter_by(provider_id=selected_referral.provider_id, status="approved")
            .order_by(ProviderApplicationRecordORM.created_at.desc())
            .first()
        )
        if provider_application is None:
            raise HTTPException(
                status_code=409,
                detail="The selected provider is not connected to an approved dashboard",
            )
    try:
        result = confirm_referral(
            db,
            session_id,
            share_consent=payload.share_consent,
            send_directly=payload.send_directly,
            contact_verified=session.phone_verified_at is not None,
            is_production=is_production,
            is_demo=settings.public_demo_mode,
            family_subject=family_principal.subject if family_principal else None,
            require_contact_verification=settings.phone_verification_required,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result["status"] == "pending_operator_review":
        referral = db.query(ReferralRecordORM).filter_by(session_id=session_id).one_or_none()
        if referral is not None:
            try:
                notify_staff_of_referral(
                    db,
                    settings=settings,
                    referral_id=referral.id,
                )
            except NotificationDeliveryError as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Referral notification could not be queued",
                ) from exc
    elif result["status"] == "pending_provider_response":
        referral = db.get(ReferralRecordORM, result["reference_id"])
        provider = db.get(ProviderRecordORM, result["provider_id"])
        if referral is None or provider is None or provider_application is None:
            raise HTTPException(
                status_code=409,
                detail="The selected provider dashboard is unavailable",
            )
        create_in_app_notification(
            db,
            recipient_subject=provider_application.auth0_subject,
            notification_type="new_provider_referral",
            title="New patient care request",
            body="A family submitted a consented, contact-verified request to your organization.",
            resource_id=referral.id,
        )
        provider_email = (provider.contact_json or {}).get("email") or (
            provider_application.contact_email
        )
        if provider_email:
            try:
                notify_provider_of_new_request(
                    db,
                    settings=settings,
                    provider_email=provider_email,
                    provider_name=provider.name,
                    referral_id=referral.id,
                    family_name=None,
                    care_summary=(
                        "A new consented care request is available in your authenticated "
                        "provider dashboard."
                    ),
                )
            except NotificationDeliveryError as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Referral notification could not be queued",
                ) from exc
        db.commit()
        event_broker.publish_sync(
            event_type="new_referral",
            data={
                "referral_id": referral.id,
                "tracking_code": referral.tracking_code,
                "provider_id": referral.provider_id,
                "status": referral.status,
            },
            user_ids={provider_application.auth0_subject},
        )
        publish_admin_event(
            "referral_created",
            {
                "referral_id": referral.id,
                "tracking_code": referral.tracking_code,
                "provider_id": referral.provider_id,
                "status": referral.status,
            },
        )
    if result["status"] == "pending_operator_review":
        db.commit()
        publish_admin_event(
            "referral_created",
            {
                "referral_id": result["reference_id"],
                "tracking_code": result.get("tracking_code"),
                "provider_id": result["provider_id"],
                "status": result["status"],
            },
        )
    return result
