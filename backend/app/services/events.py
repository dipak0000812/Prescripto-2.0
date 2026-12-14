from __future__ import annotations

import asyncio
import json
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

_DEFAULT_ADMIN_ROLES = frozenset({"admin", "staff"})


@dataclass
class EventSubscriber:
    """In-memory subscriber queue bound to an authenticated SSE client."""

    subject: str
    roles: frozenset[str]
    permissions: frozenset[str]
    queue: asyncio.Queue[dict[str, Any]] | None = None
    loop: asyncio.AbstractEventLoop | None = None
    allowed_types: frozenset[str] | None = None
    excluded_types: frozenset[str] = field(default_factory=frozenset)
    buffer: deque[dict[str, Any]] = field(default_factory=deque)

    def matches(
        self,
        *,
        event_type: str,
        user_ids: frozenset[str],
        roles: frozenset[str],
    ) -> bool:
        if self.allowed_types is not None and event_type not in self.allowed_types:
            return False
        if event_type in self.excluded_types:
            return False
        if user_ids and self.subject in user_ids:
            return True
        if not roles:
            return False
        if roles.intersection(self.roles):
            return True
        if "admin" in roles and "view:admin_dashboard" in self.permissions:
            return True
        return "staff" in roles and "read:operator" in self.permissions

    def enqueue(self, payload: dict[str, Any]) -> None:
        if self.queue is not None and self.loop is not None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.queue.put_nowait, payload)
            return
        self.buffer.append(payload)

    def drain_nowait(self) -> list[dict[str, Any]]:
        items = list(self.buffer)
        self.buffer.clear()
        return items


class EventBroker:
    """Thread-safe in-process pub/sub broker for dashboard and notification SSE updates.

    Note: In-process pub/sub works for single-process deployments (one Uvicorn worker).
    Horizontal scaling across multiple instances or workers requires backing this broker
    with Redis Pub/Sub.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[int] = set()
        self._registry: dict[int, EventSubscriber] = {}

    def subscribe(
        self,
        *,
        subject: str,
        roles: set[str] | frozenset[str],
        permissions: set[str] | frozenset[str],
        queue: asyncio.Queue[dict[str, Any]] | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
        allowed_types: set[str] | frozenset[str] | None = None,
        excluded_types: set[str] | frozenset[str] = frozenset(),
    ) -> EventSubscriber:
        subscriber = EventSubscriber(
            subject=subject,
            roles=frozenset(roles),
            permissions=frozenset(permissions),
            queue=queue,
            loop=loop,
            allowed_types=frozenset(allowed_types) if allowed_types is not None else None,
            excluded_types=frozenset(excluded_types),
        )
        key = id(subscriber)
        with self._lock:
            self._subscribers.add(key)
            self._registry[key] = subscriber
        return subscriber

    def unsubscribe(self, subscriber: EventSubscriber) -> None:
        key = id(subscriber)
        with self._lock:
            self._subscribers.discard(key)
            self._registry.pop(key, None)

    def publish_sync(
        self,
        *,
        event_type: str,
        data: dict[str, Any],
        roles: set[str] | frozenset[str] = frozenset(),
        user_ids: set[str] | frozenset[str] = frozenset(),
    ) -> int:
        payload = {
            "type": event_type,
            "timestamp": datetime.now(UTC).isoformat(),
            "data": data,
        }
        target_roles = frozenset(roles)
        target_users = frozenset(user_ids)
        with self._lock:
            targets = [
                sub
                for sub in self._registry.values()
                if sub.matches(event_type=event_type, user_ids=target_users, roles=target_roles)
            ]
        for subscriber in targets:
            subscriber.enqueue(payload)
        return len(targets)

    def reset(self) -> None:
        with self._lock:
            self._subscribers.clear()
            self._registry.clear()


event_broker = EventBroker()


def publish_admin_event(event_type: str, data: dict[str, Any]) -> int:
    return event_broker.publish_sync(
        event_type=event_type,
        data=data,
        roles=_DEFAULT_ADMIN_ROLES,
    )


def format_sse(event_type: str, data: dict[str, Any]) -> str:
    encoded = json.dumps(data, separators=(",", ":"))
    return f"event: {event_type}\ndata: {encoded}\n\n"
