import json
import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session, get_session_factory
from app.db.tables import InAppNotificationRecordORM
from app.security.auth0 import (
    READ_NOTIFICATIONS,
    AuthPrincipal,
    CredentialsDep,
    get_current_principal,
    require_permission,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
NotificationPrincipal = Annotated[
    AuthPrincipal,
    Depends(require_permission(READ_NOTIFICATIONS)),
]


class NotificationItem(BaseModel):
    id: str
    type: str
    title: str
    body: str
    resource_id: str | None
    read_at: str | None
    created_at: str


class NotificationList(BaseModel):
    items: list[NotificationItem]
    unread_count: int


def _notification_item(record: InAppNotificationRecordORM) -> NotificationItem:
    return NotificationItem(
        id=record.id,
        type=record.notification_type,
        title=record.title,
        body=record.body,
        resource_id=record.resource_id,
        read_at=record.read_at.isoformat() if record.read_at else None,
        created_at=record.created_at.isoformat(),
    )


@router.get("", response_model=NotificationList)
def list_notifications(
    db: DbSession,
    principal: NotificationPrincipal,
) -> NotificationList:
    rows = (
        db.query(InAppNotificationRecordORM)
        .filter_by(recipient_subject=principal.subject)
        .order_by(InAppNotificationRecordORM.created_at.desc())
        .limit(50)
        .all()
    )
    unread_count = (
        db.query(InAppNotificationRecordORM)
        .filter_by(recipient_subject=principal.subject, read_at=None)
        .count()
    )
    return NotificationList(
        items=[_notification_item(row) for row in rows],
        unread_count=unread_count,
    )


@router.patch("/{notification_id}/read", response_model=NotificationItem)
def mark_notification_read(
    notification_id: str,
    db: DbSession,
    principal: NotificationPrincipal,
) -> NotificationItem:
    record = (
        db.query(InAppNotificationRecordORM)
        .filter_by(id=notification_id, recipient_subject=principal.subject)
        .one_or_none()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if record.read_at is None:
        record.read_at = datetime.now(UTC)
        db.flush()
    return _notification_item(record)


@router.get("/stream")
def stream_notifications(
    credentials: CredentialsDep,
    settings: SettingsDep,
) -> StreamingResponse:
    principal = get_current_principal(credentials, settings)

    def events():
        seen: set[str] = set()
        for _ in range(60):
            with get_session_factory()() as db:
                rows = (
                    db.query(InAppNotificationRecordORM)
                    .filter_by(recipient_subject=principal.subject)
                    .order_by(InAppNotificationRecordORM.created_at.desc())
                    .limit(20)
                    .all()
                )
            for record in reversed(rows):
                if record.id in seen:
                    continue
                seen.add(record.id)
                payload = json.dumps(
                    _notification_item(record).model_dump(mode="json"),
                    separators=(",", ":"),
                )
                yield f"event: notification\ndata: {payload}\n\n"
            yield ": keep-alive\n\n"
            time.sleep(10)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
