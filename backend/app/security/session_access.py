import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import SessionRecord

DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def session_cookie_name(session_id: str) -> str:
    return f"zenkai_session_{session_id}"


def issue_session_access(
    session: SessionRecord,
    *,
    settings: Settings,
) -> tuple[str, datetime]:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(hours=settings.session_access_ttl_hours)
    session.access_token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    session.access_token_expires_at = expires_at
    return token, expires_at


def set_session_access_cookie(
    response: Response,
    *,
    session_id: str,
    token: str,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=session_cookie_name(session_id),
        value=token,
        max_age=settings.session_access_ttl_hours * 60 * 60,
        httponly=True,
        secure=settings.app_env.strip().lower() == "production",
        samesite="lax",
        path=f"/sessions/{session_id}",
    )


def require_session_access(
    session_id: str,
    request: Request,
    db: DbSession,
    settings: SettingsDep,
) -> SessionRecord:
    session = db.get(SessionRecord, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found or access denied")

    token = request.cookies.get(session_cookie_name(session_id))
    token_hash = session.access_token_hash
    expires_at = session.access_token_expires_at
    if not token or not token_hash or expires_at is None:
        raise HTTPException(status_code=404, detail="Session not found or access denied")

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=404, detail="Session not found or access denied")

    supplied_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if not compare_digest(supplied_hash, token_hash):
        raise HTTPException(status_code=404, detail="Session not found or access denied")
    return session
