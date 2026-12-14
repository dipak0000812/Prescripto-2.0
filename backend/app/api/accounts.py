import json
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import PatientProfileRecordORM, UserRecordORM
from app.security.auth import (
    authenticate_user,
    clear_auth_cookie,
    create_access_token,
    hash_password,
    set_auth_cookie,
)
from app.security.auth0 import (
    CREATE_CARE_REQUESTS,
    PROVIDER_PERMISSIONS,
    PROVIDER_ROLE,
    ROLE_PERMISSIONS,
    AuthPrincipal,
    effective_roles,
    get_current_principal,
    require_permission,
)

router = APIRouter(prefix="/account", tags=["accounts"])
auth_router = APIRouter(prefix="/auth", tags=["authentication"])

DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
AccountPrincipal = Annotated[AuthPrincipal, Depends(get_current_principal)]
PatientPrincipal = Annotated[
    AuthPrincipal,
    Depends(require_permission(CREATE_CARE_REQUESTS)),
]


def _normalize_email(value: str) -> str:
    normalized = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
        raise ValueError("Provide a valid email address")
    return normalized


class SignupRequest(BaseModel):
    email: str = Field(..., max_length=320)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=255)
    role: Literal["provider_applicant"] = "provider_applicant"

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Provide your full name")
        return cleaned


class PatientSignupRequest(BaseModel):
    email: str = Field(..., max_length=320)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=255)
    role: Literal["patient"] = "patient"

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Provide your full name")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=320)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)


class AccountSyncRequest(BaseModel):
    email: str | None = Field(default=None, max_length=320)
    name: str | None = Field(default=None, max_length=255)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _normalize_email(value)


class PatientProfile(BaseModel):
    display_name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=32)
    relationship_to_recipient: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=12)
    care_recipient_age: int | None = Field(default=None, ge=1, le=120)
    medical_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Provide a display name of at least 2 characters")
        return cleaned

    @field_validator("medical_notes", "relationship_to_recipient", "city", "state")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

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
        elif normalized.startswith("0") and len(normalized) == 11:
            normalized = normalized[1:]
        if not re.fullmatch(r"[6-9][0-9]{9}", normalized):
            raise ValueError("Provide a valid Indian 10-digit mobile number")
        return f"+91{normalized}"

    @field_validator("postal_code")
    @classmethod
    def validate_postal_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not re.fullmatch(r"[0-9]{6}", cleaned):
            raise ValueError("Provide a valid six-digit Indian PIN code")
        return cleaned


class AccountResponse(BaseModel):
    subject: str
    email: str | None
    name: str | None
    roles: list[str]
    permissions: list[str]


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: AccountResponse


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


def _principal_for_user(db: Session, user: UserRecordORM) -> AuthPrincipal:
    raw_roles = [role for role in (user.roles_json or []) if role in ROLE_PERMISSIONS]
    permissions: set[str] = set()
    for role in raw_roles:
        permissions.update(ROLE_PERMISSIONS[role])
    base = AuthPrincipal(
        subject=user.auth0_subject,
        permissions=frozenset(permissions),
        roles=frozenset(raw_roles),
    )
    resolved_roles = effective_roles(db, base)
    for role in resolved_roles:
        if role in ROLE_PERMISSIONS:
            permissions.update(ROLE_PERMISSIONS[role])
    return AuthPrincipal(
        subject=user.auth0_subject,
        permissions=frozenset(permissions),
        roles=resolved_roles,
    )


def _issue_session_response(
    *,
    db: Session,
    user: UserRecordORM,
    response: Response,
    settings: Settings,
) -> AuthTokenResponse:
    principal = _principal_for_user(db, user)
    token = create_access_token(
        subject=user.auth0_subject,
        roles=sorted(principal.roles),
        settings=settings,
    )
    set_auth_cookie(response, token, settings)
    return AuthTokenResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=_account_response(db, principal),
    )


def _profile_cipher(settings: Settings) -> Fernet:
    if not settings.family_profile_encryption_configured:
        raise HTTPException(
            status_code=503,
            detail="Patient profile encryption is not configured",
        )
    return Fernet(settings.family_profile_encryption_key.strip().encode())


def _register_user_with_role(
    *,
    email: str,
    password: str,
    full_name: str,
    role: str,
    response: Response,
    db: Session,
    settings: Settings,
) -> AuthTokenResponse:
    existing = db.query(UserRecordORM).filter(UserRecordORM.email == email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists",
        )

    user = UserRecordORM(
        auth0_subject=f"local|{uuid.uuid4()}",
        email=email,
        display_name=full_name,
        roles_json=[role],
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add(user)
    db.flush()
    return _issue_session_response(
        db=db,
        user=user,
        response=response,
        settings=settings,
    )


@auth_router.post(
    "/signup",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def signup(
    payload: SignupRequest,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
) -> AuthTokenResponse:
    return _register_user_with_role(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        role=payload.role,
        response=response,
        db=db,
        settings=settings,
    )


@auth_router.post(
    "/patient/signup",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def patient_signup(
    payload: PatientSignupRequest,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
) -> AuthTokenResponse:
    return _register_user_with_role(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        role=payload.role,
        response=response,
        db=db,
        settings=settings,
    )


@auth_router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
) -> AuthTokenResponse:
    user = authenticate_user(
        email=payload.email,
        password=payload.password,
        db=db,
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    return _issue_session_response(
        db=db,
        user=user,
        response=response,
        settings=settings,
    )


@auth_router.post("/logout")
def logout(
    response: Response,
    settings: SettingsDep,
) -> dict[str, str]:
    clear_auth_cookie(response, settings)
    return {"message": "Successfully logged out"}


@auth_router.get("/me", response_model=AccountResponse)
def read_auth_me(
    db: DbSession,
    principal: AccountPrincipal,
) -> AccountResponse:
    return _account_response(db, principal)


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


@router.get(
    "/patient-profile",
    response_model=PatientProfile | None,
    response_model_exclude_none=True,
)
def get_patient_profile(
    db: DbSession,
    settings: SettingsDep,
    principal: PatientPrincipal,
) -> PatientProfile | None:
    record = db.get(PatientProfileRecordORM, principal.subject)
    if record is None:
        return None
    try:
        profile_json = _profile_cipher(settings).decrypt(record.encrypted_profile.encode())
    except InvalidToken as exc:
        raise HTTPException(
            status_code=500,
            detail="Stored patient profile could not be decrypted",
        ) from exc
    return PatientProfile.model_validate(json.loads(profile_json))


@router.put(
    "/patient-profile",
    response_model=PatientProfile,
    response_model_exclude_none=True,
)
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
