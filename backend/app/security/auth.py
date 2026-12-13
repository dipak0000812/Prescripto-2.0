from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import HTTPException, Response
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.tables import UserRecordORM

AUTH_COOKIE_NAME = "zenkai_auth_token"
_PASSWORD_HASHER = PasswordHasher()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    try:
        return _PASSWORD_HASHER.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def hash_password(password: str) -> str:
    """Hash a password using Argon2."""
    return _PASSWORD_HASHER.hash(password)


def create_access_token(
    *,
    subject: str,
    roles: list[str],
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed HS256 JWT access token for a local user."""
    secret = settings.jwt_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=503,
            detail="JWT authentication is not configured",
        )
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": subject,
        "roles": roles,
        "iat": now,
        "exp": now + delta,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate an HS256 JWT access token."""
    secret = settings.jwt_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=503,
            detail="JWT authentication is not configured",
        )
    try:
        return jwt.decode(token, secret, algorithms=["HS256"])
    except ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def set_auth_cookie(response: Response, token: str, settings: Settings) -> None:
    """Set the HTTP-only authentication cookie."""
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def clear_auth_cookie(response: Response, settings: Settings) -> None:
    """Clear the HTTP-only authentication cookie."""
    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
    )


def authenticate_user(
    *,
    email: str,
    password: str,
    db: Session,
) -> UserRecordORM | None:
    """Validate an email/password pair against an active local user record."""
    normalized_email = email.strip().lower()
    user = db.query(UserRecordORM).filter(UserRecordORM.email == normalized_email).first()
    if user is None or not user.is_active or not user.password_hash:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
