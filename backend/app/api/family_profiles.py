from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import (
    FamilyProfileResumeTokenRecordORM,
    FamilyProfileVerificationRecordORM,
    SavedFamilyProfileRecordORM,
    SessionRecord,
)
from app.models.intake import IntakeRecord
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
from app.services.conversation import create_resumed_session
from app.services.family_profiles import (
    FAMILY_PROFILE_RETENTION_DAYS,
    FamilyProfileConfigurationError,
    issue_resume_token,
    load_profile_intake,
    phone_lookup_hash,
    resume_token_hash,
    save_family_profile,
)

router = APIRouter(prefix="/family-profiles", tags=["family profiles"])
session_router = APIRouter(prefix="/sessions", tags=["family profiles"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
GENERIC_RESUME_MESSAGE = (
    "If an active saved profile exists for this number, a code has been sent."
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class SaveFamilyProfileRequest(BaseModel):
    save_for_future: bool


class PhoneRequest(BaseModel):
    phone: str = Field(min_length=10, max_length=20)


class ResumeCodeRequest(PhoneRequest):
    code: str = Field(pattern=r"^[0-9]{4,10}$")


class ResumeProfileRequest(BaseModel):
    profile_id: str = Field(min_length=1, max_length=36)
    resume_token: str = Field(min_length=32, max_length=128)


class DeleteProfilesRequest(BaseModel):
    resume_token: str = Field(min_length=32, max_length=128)


def _ensure_available(settings: Settings) -> None:
    if settings.public_demo_mode:
        raise HTTPException(
            status_code=403,
            detail="Saved family profiles are disabled in public demo mode",
        )
    if not settings.twilio_verification_configured:
        raise HTTPException(status_code=503, detail="Phone verification is not configured")
    if not settings.family_profile_encryption_configured:
        raise HTTPException(
            status_code=503,
            detail="Saved family profiles are not configured",
        )


def _profile_summary(
    profile: SavedFamilyProfileRecordORM,
    *,
    settings: Settings,
) -> dict:
    intake = load_profile_intake(profile, settings=settings)
    return {
        "profile_id": profile.id,
        "recipient_age": intake.care_recipient.age,
        "city": (
            intake.location_preferences.preferred_city
            or intake.care_recipient.current_location.city
        ),
        "postal_code": intake.preferred_postal_code(),
        "care_types": intake.care_needs.requested_care_types,
        "saved_at": profile.created_at.isoformat(),
        "expires_at": profile.expires_at.isoformat(),
    }


@session_router.post(
    "/{session_id}/saved-profile",
    status_code=status.HTTP_201_CREATED,
)
def save_profile(
    session_id: str,
    payload: SaveFamilyProfileRequest,
    db: DbSession,
    settings: SettingsDep,
    session: Annotated[SessionRecord, Depends(require_session_access)],
) -> dict:
    if session.id != session_id:
        raise HTTPException(status_code=404, detail="Session not found")
    if not payload.save_for_future:
        raise HTTPException(status_code=400, detail="Explicit saved-profile consent is required")
    if session.phone_verified_at is None:
        raise HTTPException(status_code=403, detail="Verify your mobile number before saving")
    _ensure_available(settings)
    intake = IntakeRecord.model_validate(session.intake.structured_json if session.intake else {})
    if intake.consent.consent_to_store_information is not True:
        raise HTTPException(status_code=403, detail="Consent to store information is required")
    if intake.consent.consent_to_contact is not True:
        raise HTTPException(status_code=403, detail="Consent to contact is required")
    try:
        profile = save_family_profile(
            db,
            intake,
            phone=intake.caller.phone or "",
            settings=settings,
        )
    except (FamilyProfileConfigurationError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "saved": True,
        "expires_at": profile.expires_at.isoformat(),
        "retention_days": FAMILY_PROFILE_RETENTION_DAYS,
    }


@router.post("/resume/start", status_code=status.HTTP_202_ACCEPTED)
def start_resume(
    payload: PhoneRequest,
    db: DbSession,
    settings: SettingsDep,
) -> dict:
    _ensure_available(settings)
    phone = normalize_indian_phone(payload.phone)
    if phone is None:
        raise HTTPException(status_code=400, detail="Provide a valid Indian mobile number")
    try:
        lookup_hash = phone_lookup_hash(phone, settings=settings)
    except FamilyProfileConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    now = datetime.now(UTC)
    profile = (
        db.query(SavedFamilyProfileRecordORM)
        .filter(
            SavedFamilyProfileRecordORM.phone_lookup_hash == lookup_hash,
            SavedFamilyProfileRecordORM.expires_at > now,
        )
        .one_or_none()
    )
    if profile is not None:
        verification = db.get(FamilyProfileVerificationRecordORM, lookup_hash)
        if verification is None:
            verification = FamilyProfileVerificationRecordORM(
                phone_lookup_hash=lookup_hash,
                sent_count=0,
                attempt_count=0,
            )
            db.add(verification)
        last_sent_at = verification.last_sent_at
        if last_sent_at is not None and last_sent_at.tzinfo is None:
            last_sent_at = last_sent_at.replace(tzinfo=UTC)
        recent_sends = (
            last_sent_at is not None and now - last_sent_at < timedelta(hours=24)
        )
        if recent_sends and verification.sent_count >= 3:
            return {"message": GENERIC_RESUME_MESSAGE}
        if last_sent_at is not None and now - last_sent_at < timedelta(seconds=60):
            return {"message": GENERIC_RESUME_MESSAGE}
        try:
            send_verification_code(phone, settings=settings)
        except ContactVerificationUnavailable as exc:
            raise HTTPException(
                status_code=502,
                detail="The verification service is temporarily unavailable",
            ) from exc
        if not recent_sends:
            verification.sent_count = 0
        verification.sent_count += 1
        verification.attempt_count = 0
        verification.last_sent_at = now
        db.flush()
    return {"message": GENERIC_RESUME_MESSAGE}


@router.post("/resume/verify")
def verify_resume_code(
    payload: ResumeCodeRequest,
    db: DbSession,
    settings: SettingsDep,
) -> dict:
    _ensure_available(settings)
    phone = normalize_indian_phone(payload.phone)
    if phone is None:
        raise HTTPException(status_code=400, detail="Provide a valid Indian mobile number")
    try:
        lookup_hash = phone_lookup_hash(phone, settings=settings)
    except FamilyProfileConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    verification = db.get(FamilyProfileVerificationRecordORM, lookup_hash)
    if verification is None or verification.sent_count == 0:
        return {
            "verified": False,
            "profiles": [],
            "resume_token": None,
        }
    if verification.attempt_count >= 5:
        return {
            "verified": False,
            "profiles": [],
            "resume_token": None,
        }
    try:
        verified = check_verification_code(phone, payload.code, settings=settings)
    except ContactVerificationUnavailable as exc:
        raise HTTPException(
            status_code=502,
            detail="The verification service is temporarily unavailable",
        ) from exc
    verification.attempt_count += 1
    if not verified:
        db.flush()
        return {
            "verified": False,
            "profiles": [],
            "resume_token": None,
        }

    now = datetime.now(UTC)
    profiles = (
        db.query(SavedFamilyProfileRecordORM)
        .filter(
            SavedFamilyProfileRecordORM.phone_lookup_hash == lookup_hash,
            SavedFamilyProfileRecordORM.expires_at > now,
        )
        .all()
    )
    db.delete(verification)
    if not profiles:
        db.flush()
        return {
            "verified": True,
            "profiles": [],
            "resume_token": None,
        }
    try:
        summaries = [_profile_summary(profile, settings=settings) for profile in profiles]
    except FamilyProfileConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    token = issue_resume_token(db, lookup_hash, now=now)
    db.flush()
    return {"verified": True, "profiles": summaries, "resume_token": token}


@router.post("/resume")
def resume_profile(
    payload: ResumeProfileRequest,
    db: DbSession,
    settings: SettingsDep,
    response: Response,
) -> dict:
    _ensure_available(settings)
    token_hash = resume_token_hash(payload.resume_token)
    token_row = (
        db.query(FamilyProfileResumeTokenRecordORM)
        .filter_by(token_hash=token_hash)
        .with_for_update()
        .one_or_none()
    )
    now = datetime.now(UTC)
    if token_row is None or _utc(token_row.expires_at) <= now:
        raise HTTPException(status_code=401, detail="Resume authorization has expired")
    profile = db.get(SavedFamilyProfileRecordORM, payload.profile_id)
    if (
        profile is None
        or profile.phone_lookup_hash != token_row.phone_lookup_hash
        or _utc(profile.expires_at) <= now
    ):
        raise HTTPException(status_code=404, detail="Saved profile not found")
    try:
        intake = load_profile_intake(profile, settings=settings)
    except FamilyProfileConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    db.delete(token_row)
    session = create_resumed_session(db, intake)
    access_token, _ = issue_session_access(session, settings=settings)
    set_session_access_cookie(
        response,
        session_id=session.id,
        token=access_token,
        settings=settings,
    )
    db.flush()
    return {
        "session_id": session.id,
        "state": session.current_state,
        "greeting": session.messages[0].content,
    }


@router.post("/delete")
def delete_saved_profiles(
    payload: DeleteProfilesRequest,
    db: DbSession,
    settings: SettingsDep,
) -> dict:
    _ensure_available(settings)
    token_hash = resume_token_hash(payload.resume_token)
    token_row = (
        db.query(FamilyProfileResumeTokenRecordORM)
        .filter_by(token_hash=token_hash)
        .with_for_update()
        .one_or_none()
    )
    now = datetime.now(UTC)
    if token_row is None or _utc(token_row.expires_at) <= now:
        raise HTTPException(status_code=401, detail="Resume authorization has expired")
    deleted = (
        db.query(SavedFamilyProfileRecordORM)
        .filter_by(phone_lookup_hash=token_row.phone_lookup_hash)
        .delete(synchronize_session=False)
    )
    db.delete(token_row)
    db.flush()
    return {"deleted": deleted}
