import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.tables import (
    FamilyProfileResumeTokenRecordORM,
    SavedFamilyProfileRecordORM,
)
from app.models.intake import (
    CallerInfo,
    CareNeedsInfo,
    CareRecipientInfo,
    FinancialInfo,
    IntakeRecord,
    LocationInfo,
    LocationPreferences,
    PreferencesInfo,
    TimingInfo,
)
from app.services.contact_verification import normalize_indian_phone

FAMILY_PROFILE_RETENTION_DAYS = 90
RESUME_TOKEN_TTL = timedelta(minutes=5)


class FamilyProfileConfigurationError(Exception):
    pass


def _fernet(settings: Settings) -> Fernet:
    key = settings.family_profile_encryption_key.strip().encode()
    if not key:
        raise FamilyProfileConfigurationError("Family profile encryption is not configured")
    try:
        return Fernet(key)
    except (ValueError, TypeError) as exc:
        raise FamilyProfileConfigurationError(
            "Family profile encryption key is invalid"
        ) from exc


def phone_lookup_hash(phone: str, *, settings: Settings) -> str:
    key = settings.family_profile_encryption_key.strip().encode()
    try:
        key_material = base64.urlsafe_b64decode(key)
    except (ValueError, TypeError) as exc:
        raise FamilyProfileConfigurationError(
            "Family profile encryption key is invalid"
        ) from exc
    return hmac.new(key_material, b"phone-lookup:" + phone.encode(), hashlib.sha256).hexdigest()


def _reusable_intake(intake: IntakeRecord, phone: str) -> IntakeRecord:
    care_recipient_location = intake.care_recipient.current_location
    location_preferences = intake.location_preferences
    return IntakeRecord(
        caller=CallerInfo(
            name=intake.caller.name,
            phone=phone,
            relationship_to_care_recipient=intake.caller.relationship_to_care_recipient,
        ),
        care_recipient=CareRecipientInfo(
            age=intake.care_recipient.age,
            relationship_descriptor=intake.care_recipient.relationship_descriptor,
            current_location=LocationInfo(
                city=care_recipient_location.city,
                state=care_recipient_location.state,
                postal_code=care_recipient_location.postal_code,
            ),
        ),
        care_needs=CareNeedsInfo(
            requested_care_types=list(intake.care_needs.requested_care_types),
            activities_of_daily_living=intake.care_needs.activities_of_daily_living,
            instrumental_needs=intake.care_needs.instrumental_needs,
            memory_concerns=intake.care_needs.memory_concerns,
            wandering_risk=intake.care_needs.wandering_risk,
            fall_risk=intake.care_needs.fall_risk,
            behavioral_support_needed=intake.care_needs.behavioral_support_needed,
            overnight_support_needed=intake.care_needs.overnight_support_needed,
            medical_equipment=list(intake.care_needs.medical_equipment),
            conditions_relevant_to_care=list(
                intake.care_needs.conditions_relevant_to_care
            ),
        ),
        timing=TimingInfo(
            urgency=intake.timing.urgency,
            desired_start_date=intake.timing.desired_start_date,
            temporary_or_long_term=intake.timing.temporary_or_long_term,
        ),
        location_preferences=LocationPreferences(
            preferred_city=location_preferences.preferred_city,
            preferred_state=location_preferences.preferred_state,
            postal_code=location_preferences.postal_code,
            maximum_distance_km=location_preferences.maximum_distance_km,
            must_remain_near_family=location_preferences.must_remain_near_family,
        ),
        financial=FinancialInfo(
            monthly_budget_min=intake.financial.monthly_budget_min,
            monthly_budget_max=intake.financial.monthly_budget_max,
            budget_discussed=intake.financial.budget_discussed,
            payment_sources=list(intake.financial.payment_sources),
        ),
        preferences=PreferencesInfo(
            language_preferences=list(intake.preferences.language_preferences),
            cultural_preferences=list(intake.preferences.cultural_preferences),
            private_room_required=intake.preferences.private_room_required,
            pet_friendly=intake.preferences.pet_friendly,
            gender_preferences_for_caregiver=intake.preferences.gender_preferences_for_caregiver,
            transportation_available=intake.preferences.transportation_available,
            amenities=list(intake.preferences.amenities),
            deal_breakers=list(intake.preferences.deal_breakers),
        ),
    )


def save_family_profile(
    db: Session,
    intake: IntakeRecord,
    *,
    phone: str,
    settings: Settings,
    now: datetime | None = None,
) -> SavedFamilyProfileRecordORM:
    current_time = now or datetime.now(UTC)
    normalized_phone = normalize_indian_phone(phone)
    if normalized_phone is None:
        raise ValueError("A valid Indian mobile number is required")
    reusable = _reusable_intake(intake, normalized_phone)
    encrypted_profile = _fernet(settings).encrypt(
        reusable.model_dump_json().encode()
    ).decode()
    lookup_hash = phone_lookup_hash(normalized_phone, settings=settings)
    profile = (
        db.query(SavedFamilyProfileRecordORM)
        .filter_by(phone_lookup_hash=lookup_hash)
        .one_or_none()
    )
    if profile is None:
        profile = SavedFamilyProfileRecordORM(
            phone_lookup_hash=lookup_hash,
            encrypted_profile=encrypted_profile,
            created_at=current_time,
            updated_at=current_time,
            expires_at=current_time + timedelta(days=FAMILY_PROFILE_RETENTION_DAYS),
        )
        db.add(profile)
    else:
        profile.encrypted_profile = encrypted_profile
        profile.created_at = current_time
        profile.updated_at = current_time
        profile.expires_at = current_time + timedelta(days=FAMILY_PROFILE_RETENTION_DAYS)
    db.flush()
    return profile


def load_profile_intake(
    profile: SavedFamilyProfileRecordORM,
    *,
    settings: Settings,
) -> IntakeRecord:
    try:
        plaintext = _fernet(settings).decrypt(profile.encrypted_profile.encode())
        payload = json.loads(plaintext)
    except (InvalidToken, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FamilyProfileConfigurationError(
            "Saved family profile could not be decrypted"
        ) from exc
    return IntakeRecord.model_validate(payload)


def issue_resume_token(
    db: Session,
    phone_hash: str,
    *,
    now: datetime | None = None,
) -> str:
    current_time = now or datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    db.add(
        FamilyProfileResumeTokenRecordORM(
            token_hash=token_hash,
            phone_lookup_hash=phone_hash,
            expires_at=current_time + RESUME_TOKEN_TTL,
            created_at=current_time,
        )
    )
    db.flush()
    return token


def resume_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
