import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.security.auth0 import (
    AuthPrincipal,
    CredentialsDep,
    effective_roles,
    get_current_principal,
)
from app.services.events import event_broker, format_sse

router = APIRouter(tags=["events"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

DEFAULT_HEARTBEAT_SECONDS = 20.0


@router.get("/events")
async def stream_events(
    request: Request,
    credentials: CredentialsDep,
    settings: SettingsDep,
    db: DbSession,
    heartbeat_seconds: float = Query(default=DEFAULT_HEARTBEAT_SECONDS, ge=0.1, le=60.0),
    max_events: int | None = Query(default=None, ge=1, le=100),
) -> StreamingResponse:
    """Authenticated SSE stream delivering role- and user-scoped live events."""
    principal: AuthPrincipal = get_current_principal(credentials, settings, request=request, db=db)
    resolved_roles = effective_roles(db, principal)
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict] = asyncio.Queue()
    subscriber = event_broker.subscribe(
        subject=principal.subject,
        roles=resolved_roles,
        permissions=principal.permissions,
        queue=queue,
        loop=loop,
        excluded_types=frozenset({"notification"}),
    )

    async def event_stream():
        sent = 0
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                    yield format_sse(event["type"], event)
                    sent += 1
                    if max_events is not None and sent >= max_events:
                        break
                except TimeoutError:
                    yield ": heartbeat\n\n"
                    if max_events is not None:
                        break
        finally:
            event_broker.unsubscribe(subscriber)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
