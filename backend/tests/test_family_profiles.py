from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.database import Base
from app.db.tables import SavedFamilyProfileRecordORM
from app.models.enums import ConversationState
from app.models.intake import IntakeRecord
from app.services.conversation import create_resumed_session, process_user_message
from app.services.family_profiles import (
    FAMILY_PROFILE_RETENTION_DAYS,
    load_profile_intake,
    phone_lookup_hash,
    save_family_profile,
)


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        family_profile_encryption_key=Fernet.generate_key().decode(),
    )


def _intake() -> IntakeRecord:
    return IntakeRecord.model_validate(
        {
            "caller": {
                "name": "Asha Patil",
                "phone": "9876543210",
                "email": "asha@example.in",
                "relationship_to_care_recipient": "daughter",
            },
            "care_recipient": {
                "name": "Private recipient name",
                "age": 76,
                "current_location": {"city": "Pune", "postal_code": "411038"},
            },
            "care_needs": {
                "requested_care_types": ["home_care"],
                "conditions_relevant_to_care": ["post-stroke recovery"],
                "notes": "Private free-text details",
            },
            "financial": {"monthly_budget_max": 35000},
            "preferences": {"language_preferences": ["Marathi"]},
            "consent": {
                "consent_to_store_information": True,
                "consent_to_contact": True,
                "consent_to_share_with_matched_providers": True,
            },
            "safety": {
                "immediate_danger": True,
                "safety_notes": "Private safety details",
            },
        }
    )


def test_saved_profile_is_encrypted_minimized_and_expires_after_90_days() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    settings = _settings()
    now = datetime.now(UTC)

    with Session(engine) as db:
        profile = save_family_profile(
            db,
            _intake(),
            phone="+919876543210",
            settings=settings,
            now=now,
        )
        db.commit()
        stored_ciphertext = profile.encrypted_profile
        profile_id = profile.id

        assert "+919876543210" not in stored_ciphertext
        assert "Private recipient name" not in stored_ciphertext
        assert "Private free-text details" not in stored_ciphertext

        stored_profile = db.get(SavedFamilyProfileRecordORM, profile_id)
        assert stored_profile is not None
        loaded = load_profile_intake(stored_profile, settings=settings)

        assert loaded.caller.name == "Asha Patil"
        assert loaded.caller.phone == "+919876543210"
        assert loaded.caller.email is None
        assert loaded.care_recipient.name is None
        assert loaded.care_recipient.age == 76
        assert loaded.care_needs.notes is None
        assert loaded.consent.consent_to_store_information is None
        assert loaded.consent.consent_to_contact is None
        assert loaded.consent.consent_to_share_with_matched_providers is None
        assert loaded.safety.immediate_danger is False
        assert loaded.safety.safety_notes is None
        assert profile.expires_at.replace(tzinfo=UTC) == now + timedelta(
            days=FAMILY_PROFILE_RETENTION_DAYS
        )
        assert phone_lookup_hash("+919876543210", settings=settings) != "+919876543210"


def test_saving_again_updates_the_single_profile_for_a_verified_phone() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    settings = _settings()
    first_saved = datetime.now(UTC)

    with Session(engine) as db:
        first = save_family_profile(
            db,
            _intake(),
            phone="+919876543210",
            settings=settings,
            now=first_saved,
        )
        db.commit()
        profile_id = first.id

        second = save_family_profile(
            db,
            _intake(),
            phone="9876543210",
            settings=settings,
            now=first_saved + timedelta(days=20),
        )
        db.commit()

        assert second.id == profile_id
        assert db.query(SavedFamilyProfileRecordORM).count() == 1
        assert second.expires_at.replace(tzinfo=UTC) == first_saved + timedelta(
            days=20 + FAMILY_PROFILE_RETENTION_DAYS
        )


def test_resumed_session_requires_fresh_consent_and_phone_verification() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    with Session(engine) as db:
        session = create_resumed_session(db, _intake())
        db.flush()

        assert session.current_state == ConversationState.DISCLOSURE_AND_CONSENT.value
        assert session.phone_verified_at is None
        assert session.intake is not None
        assert session.intake.structured_json["consent"]["consent_to_store_information"] is None
        assert session.intake.structured_json["consent"]["consent_to_contact"] is None
        assert (
            session.intake.structured_json["consent"]["consent_to_share_with_matched_providers"]
            is None
        )
        assert "ask again before sharing" in session.messages[0].content


def test_declining_saved_profile_use_clears_prefilled_intake_for_this_visit() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    with Session(engine) as db:
        session = create_resumed_session(db, _intake())
        turn = process_user_message(
            db,
            session.id,
            "No, do not use the saved details for this visit.",
            scripted_reply=True,
        )

        assert turn.state == ConversationState.DISCLOSURE_AND_CONSENT.value
        assert turn.intake.consent.consent_to_store_information is False
        assert turn.intake.caller.phone is None
        assert turn.intake.care_recipient.age is None
        assert turn.intake.care_needs.requested_care_types == []
