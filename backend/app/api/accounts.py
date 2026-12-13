import json
import re
from datetime import UTC, datetime
from typing import Annotated

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import PatientProfileRecordORM, UserRecordORM
from app.security.auth0 import (
    CREATE_CARE_REQUESTS,
    PROVIDER_PERMISSIONS,
    PROVIDER_ROLE,
    AuthPrincipal,
    effective_roles,
    get_current_principal,
    require_permission,
)

router = APIRouter(prefix="/account", tags=["accounts"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
AccountPrincipal = Annotated[AuthPrincipal, Depends(get_current_principal)]
PatientPrincipal = Annotated[
    AuthPrincipal,
    Depends(require_permission(CREATE_CARE_REQUESTS)),
]


class AccountSyncRequest(BaseModel):
    email: str | None = Field(default=None, max_length=320)
    name: str | None = Field(default=None, max_length=255)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Provide a valid email address")
        return normalized


class PatientProfile(BaseModel):
    display_name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=16)
    relationship_to_recipient: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=6)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = re.sub(r"[\s().-]", "", value)
        if normalized.startswith("+91"):
            normalized = normalized[3:]
        elif normalized.startswith("91") and len(normalized) == 12:
            normalized = normalized[2:]
        if not re.fullmatch(r"[6-9][0-9]{9}", normalized):
            raise ValueError("Provide a valid Indian 10-digit mobile number")
        return f"+91{normalized}"

    @field_validator("postal_code")
    @classmethod
    def validate_postal_code(cls, value: str | None) -> str | None:
        if value is not None and value and not re.fullmatch(r"[0-9]{6}", value):
            raise ValueError("Provide a valid six-digit Indian PIN code")
        return value


class AccountResponse(BaseModel):
    subject: str
    email: str | None
    name: str | None
    roles: list[str]
    permissions: list[str]


def _ensure_user_record(
    db: Session,
    principal: AuthPrincipal,
    roles: frozenset[str],
) -> UserRecordORM:
    record = db.get(UserRecordORM, principal.subject)
    if record is None:
        record = UserRecordORM(
            auth0_subject=principal.subject,
            roles_json=sorted(roles),
        )
        db.add(record)
    else:
        record.roles_json = sorted(roles)
        record.updated_at = datetime.now(UTC)
    return record


def _account_response(
    db: Session,
    principal: AuthPrincipal,
) -> AccountResponse:
    roles = effective_roles(db, principal)
    permissions = set(principal.permissions)
    if PROVIDER_ROLE in roles:
        permissions.update(PROVIDER_PERMISSIONS)
    record = db.get(UserRecordORM, principal.subject)
    return AccountResponse(
        subject=principal.subject,
        email=record.email if record is not None else None,
        name=record.display_name if record is not None else None,
        roles=sorted(roles),
        permissions=sorted(permissions),
    )


def _profile_cipher(settings: Settings) -> Fernet:
    if not settings.family_profile_encryption_configured:
        raise HTTPException(
            status_code=503,
            detail="Patient profile encryption is not configured",
        )
    return Fernet(settings.family_profile_encryption_key.strip().encode())


@router.get("/me", response_model=AccountResponse)
def get_my_account(
    db: DbSession,
    principal: AccountPrincipal,
) -> AccountResponse:
    return _account_response(db, principal)


@router.post("/sync", response_model=AccountResponse)
def sync_account(
    payload: AccountSyncRequest,
    db: DbSession,
    principal: AccountPrincipal,
) -> AccountResponse:
    roles = effective_roles(db, principal)
    record = _ensure_user_record(db, principal, roles)
    if payload.email is not None:
        record.email = payload.email
    if payload.name is not None:
        record.display_name = payload.name.strip() or None
    db.flush()
    return _account_response(db, principal)


@router.get("/patient-profile", response_model=PatientProfile | None)
def get_patient_profile(
    db: DbSession,
    settings: SettingsDep,
    principal: PatientPrincipal,
) -> PatientProfile | None:
    record = db.get(PatientProfileRecordORM, principal.subject)
    if record is None:
        return None
    try:
        profile_json = _profile_cipher(settings).decrypt(
            record.encrypted_profile.encode()
        )
    except InvalidToken as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored patient profile could not be decrypted",
        ) from exc
    return PatientProfile.model_validate(json.loads(profile_json))


@router.put("/patient-profile", response_model=PatientProfile)
def save_patient_profile(
    payload: PatientProfile,
    db: DbSession,
    settings: SettingsDep,
    principal: PatientPrincipal,
) -> PatientProfile:
    cipher = _profile_cipher(settings)
    roles = effective_roles(db, principal)
    _ensure_user_record(db, principal, roles)
    record = db.get(PatientProfileRecordORM, principal.subject)
    encrypted_profile = cipher.encrypt(
        json.dumps(payload.model_dump(mode="json"), separators=(",", ":")).encode()
    ).decode()
    if record is None:
        record = PatientProfileRecordORM(
            auth0_subject=principal.subject,
            encrypted_profile=encrypted_profile,
        )
        db.add(record)
    else:
        record.encrypted_profile = encrypted_profile
        record.updated_at = datetime.now(UTC)
    db.flush()
    return payload
