import threading
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.config import Settings
from app.db.tables import (
    ProviderRecordORM,
    ProviderWaitlistRecordORM,
    ReferralRecordORM,
    UserRecordORM,
)
from app.services.events import event_broker
from app.services.notifications import (
    NotificationDeliveryError,
    create_in_app_notification,
    enqueue_notification,
)

ACCEPTED_BOOKING_STATUSES = frozenset({"accepted_by_provider", "provider_accepted"})
ACTIVE_BOOKING_STATUSES = frozenset(
    {
        "approved_by_admin",
        "sent_to_provider",
        "seen_by_provider",
        "accepted_by_provider",
        "submitted_to_provider",
        "pending_provider_response",
        "provider_accepted",
    }
)

_SQLITE_LOCKS_GUARD = threading.Lock()
_SQLITE_PROVIDER_LOCKS: dict[str, threading.RLock] = {}


def _sqlite_lock_for(provider_id: str) -> threading.RLock:
    with _SQLITE_LOCKS_GUARD:
        lock = _SQLITE_PROVIDER_LOCKS.get(provider_id)
        if lock is None:
            lock = threading.RLock()
            _SQLITE_PROVIDER_LOCKS[provider_id] = lock
        return lock


@dataclass(frozen=True)
class AvailabilitySnapshot:
    capacity: int
    active_bookings: int
    is_available: bool
    availability_status: str
    booked_until: date | None


def dates_overlap(
    start_a: date,
    end_a: date | None,
    start_b: date,
    end_b: date | None,
) -> bool:
    """Return True when two inclusive care date intervals overlap."""
    resolved_end_a = end_a or start_a
    resolved_end_b = end_b or start_b
    return resolved_end_a >= start_b and resolved_end_b >= start_a


def check_provider_availability(
    db: Session,
    *,
    provider: ProviderRecordORM,
    start_date: date,
    end_date: date | None = None,
    exclude_referral_id: str | None = None,
    statuses: frozenset[str] = ACTIVE_BOOKING_STATUSES,
) -> AvailabilitySnapshot:
    """Compute provider slot usage against capacity for the requested date window."""
    capacity = max(1, int(provider.capacity or 1))
    candidates = (
        db.query(ReferralRecordORM)
        .filter(
            ReferralRecordORM.provider_id == provider.id,
            ReferralRecordORM.status.in_(statuses),
            ReferralRecordORM.care_start_date.is_not(None),
        )
        .all()
    )
    overlapping = [
        row
        for row in candidates
        if row.id != exclude_referral_id
        and row.care_start_date is not None
        and dates_overlap(row.care_start_date, row.care_end_date, start_date, end_date)
    ]
    active_count = len(overlapping)
    if active_count >= capacity:
        booked_until = max(
            (row.care_end_date or row.care_start_date)
            for row in overlapping
            if row.care_start_date is not None
        )
        return AvailabilitySnapshot(
            capacity=capacity,
            active_bookings=active_count,
            is_available=False,
            availability_status="booked_until",
            booked_until=booked_until,
        )
    return AvailabilitySnapshot(
        capacity=capacity,
        active_bookings=active_count,
        is_available=True,
        availability_status="available",
        booked_until=None,
    )


def lock_provider_for_booking(db: Session, provider_id: str) -> ProviderRecordORM | None:
    """Lock the provider row inside the active transaction when the dialect supports FOR UPDATE."""
    query = db.query(ProviderRecordORM).filter_by(id=provider_id)
    dialect_name = db.get_bind().dialect.name
    if dialect_name != "sqlite":
        query = query.with_for_update()
    return query.one_or_none()


@contextmanager
def provider_booking_lock(
    db: Session,
    provider_id: str,
) -> Generator[ProviderRecordORM | None, None, None]:
    """Serialize booking conflict checks and commits per provider across threads and DB rows."""
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite":
        lock = _sqlite_lock_for(provider_id)
        with lock:
            db.expire_all()
            yield db.get(ProviderRecordORM, provider_id)
        return
    yield lock_provider_for_booking(db, provider_id)


def notify_next_waitlisted_user(
    db: Session,
    *,
    settings: Settings,
    provider_id: str,
    freed_start_date: date | None = None,
    freed_end_date: date | None = None,
) -> list[tuple[str, dict]]:
    """Notify the earliest compatible waiting patient when a provider booking opens up."""
    provider = db.get(ProviderRecordORM, provider_id)
    if provider is None or not provider.is_active:
        return []

    waiting_rows = (
        db.query(ProviderWaitlistRecordORM)
        .filter_by(provider_id=provider_id, status="waiting")
        .order_by(ProviderWaitlistRecordORM.created_at.asc())
        .all()
    )
    if not waiting_rows:
        return []

    now = datetime.now(UTC)
    pending_events: list[tuple[str, dict]] = []
    for entry in waiting_rows:
        target_start = entry.care_start_date or freed_start_date or now.date()
        target_end = entry.care_end_date or entry.care_start_date or freed_end_date or target_start
        if (
            freed_start_date is not None
            and entry.care_start_date is not None
            and not dates_overlap(
                entry.care_start_date,
                entry.care_end_date,
                freed_start_date,
                freed_end_date,
            )
        ):
            continue
        if settings.enable_availability_checks and not settings.public_demo_mode:
            snap = check_provider_availability(
                db,
                provider=provider,
                start_date=target_start,
                end_date=target_end,
            )
            if not snap.is_available:
                continue

        entry.status = "notified"
        entry.notified_at = now
        entry.updated_at = now
        create_in_app_notification(
            db,
            recipient_subject=entry.user_subject,
            recipient_role="patient",
            notification_type="waitlist_opening",
            title=f"Slot opened for {provider.name}",
            body=(
                f"{provider.name} now has availability for {target_start.isoformat()}. "
                "Submit your care request to claim this slot."
            ),
            resource_id=entry.id,
        )
        user = db.get(UserRecordORM, entry.user_subject)
        if user is not None and user.email:
            with suppress(NotificationDeliveryError):
                enqueue_notification(
                    db,
                    settings=settings,
                    recipient=user.email,
                    subject=f"Availability opened at {provider.name}",
                    text=(
                        f"{provider.name} has an open booking slot starting "
                        f"{target_start.isoformat()}."
                    ),
                )
        pending_events.append(
            (
                entry.user_subject,
                {
                    "waitlist_id": entry.id,
                    "provider_id": provider.id,
                    "provider_name": provider.name,
                    "care_start_date": target_start.isoformat(),
                    "status": "notified",
                },
            )
        )
        break
    return pending_events


def publish_waitlist_notifications(events: list[tuple[str, dict]]) -> None:
    """Publish waitlist_opening SSE events after transaction commit."""
    for user_subject, data in events:
        event_broker.publish_sync(
            event_type="waitlist_opening",
            data=data,
            user_ids={user_subject},
        )
