import asyncio
import json
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import InAppNotificationRecordORM
from app.security.auth0 import (
    READ_NOTIFICATIONS,
    AuthPrincipal,
    require_permission,
)
from app.services.events import event_broker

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
    recipient_role: str | None = None
    read_at: str | None
    created_at: str


class ReadAllNotificationsResponse(BaseModel):
    updated: int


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
        recipient_role=record.recipient_role,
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
        db.commit()
    return _notification_item(record)


@router.patch("/read-all", response_model=ReadAllNotificationsResponse)
def mark_all_notifications_read(
    db: DbSession,
    principal: NotificationPrincipal,
) -> ReadAllNotificationsResponse:
    """Mark all unread notifications for the authenticated user as read."""
    now = datetime.now(UTC)
    unread_rows = (
        db.query(InAppNotificationRecordORM)
        .filter_by(recipient_subject=principal.subject, read_at=None)
        .all()
    )
    for row in unread_rows:
        row.read_at = now
    if unread_rows:
        db.commit()
    return ReadAllNotificationsResponse(updated=len(unread_rows))


@router.get("/stream")
async def stream_notifications(
    request: Request,
    principal: NotificationPrincipal,
    db: DbSession,
    heartbeat_seconds: float = Query(default=20.0, ge=0.1, le=60.0),
    max_events: int | None = Query(default=None, ge=1, le=100),
) -> StreamingResponse:
    rows = (
        db.query(InAppNotificationRecordORM)
        .filter_by(recipient_subject=principal.subject)
        .order_by(InAppNotificationRecordORM.created_at.desc())
        .limit(20)
        .all()
    )
    initial_items = [
        _notification_item(record).model_dump(mode="json") for record in reversed(rows)
    ]
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict] = asyncio.Queue()
    subscriber = event_broker.subscribe(
        subject=principal.subject,
        roles=principal.roles,
        permissions=principal.permissions,
        queue=queue,
        loop=loop,
        allowed_types=frozenset({"notification"}),
    )

    async def events():
        sent = 0
        seen: set[str] = set()
        try:
            yield ": connected\n\n"
            for item in initial_items:
                item_id = item["id"]
                if item_id in seen:
                    continue
                seen.add(item_id)
                payload = json.dumps(item, separators=(",", ":"))
                yield f"event: notification\ndata: {payload}\n\n"
                sent += 1
                if max_events is not None and sent >= max_events:
                    return

            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                    if event.get("type") == "notification" and isinstance(event.get("data"), dict):
                        item = event["data"]
                        item_id = str(item.get("id", ""))
                        if not item_id or item_id in seen:
                            continue
                        seen.add(item_id)
                        payload = json.dumps(item, separators=(",", ":"))
                        yield f"event: notification\ndata: {payload}\n\n"
                        sent += 1
                        if max_events is not None and sent >= max_events:
                            break
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    if max_events is not None:
                        break
        finally:
            event_broker.unsubscribe(subscriber)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
