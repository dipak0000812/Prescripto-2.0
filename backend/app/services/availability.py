from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.db.tables import ProviderRecordORM, ReferralRecordORM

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
) -> AvailabilitySnapshot:
    """Compute provider slot usage against capacity for the requested date window."""
    capacity = max(1, int(provider.capacity or 1))
    candidates = (
        db.query(ReferralRecordORM)
        .filter(
            ReferralRecordORM.provider_id == provider.id,
            ReferralRecordORM.status.in_(ACTIVE_BOOKING_STATUSES),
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
