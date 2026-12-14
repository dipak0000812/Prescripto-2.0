import secrets
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.tables import ReferralRecordORM, RequestEventRecordORM

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_unique_tracking_code(db: Session) -> str:
    """Generate a unique human-friendly referral tracking code."""
    for _ in range(16):
        candidate = "ZNK-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
        exists = db.query(ReferralRecordORM.id).filter_by(tracking_code=candidate).first()
        if exists is None:
            return candidate
    raise RuntimeError("Unable to generate a unique tracking code")


def generate_unique_request_code(db: Session, *, year: int | None = None) -> str:
    """Generate a permanent, monotonic ZK-YYYY-NNNNNN request ID that is never reused."""
    target_year = year if year is not None else datetime.now(UTC).year
    statement = text(
        "INSERT INTO request_code_sequences (year, last_value) VALUES (:year, 1) "
        "ON CONFLICT (year) DO UPDATE SET last_value = request_code_sequences.last_value + 1 "
        "RETURNING last_value"
    )
    for _ in range(32):
        seq = int(db.execute(statement, {"year": target_year}).scalar_one())
        candidate = f"ZK-{target_year}-{seq:06d}"
        exists = db.query(ReferralRecordORM.id).filter_by(request_code=candidate).first()
        if exists is None:
            return candidate
    raise RuntimeError("Unable to generate a unique permanent request code")


def record_request_event(
    db: Session,
    *,
    referral_id: str,
    event: str,
    from_status: str | None,
    to_status: str,
    actor_type: str,
    actor_role: str,
    actor_id: str,
    notes: str | None = None,
    metadata: dict | None = None,
) -> RequestEventRecordORM:
    """Append an immutable status transition event to the request history."""
    record = RequestEventRecordORM(
        referral_id=referral_id,
        event=event,
        from_status=from_status,
        to_status=to_status,
        actor_type=actor_type,
        actor_role=actor_role,
        actor_id=actor_id,
        notes=notes,
        metadata_json=metadata or {},
    )
    db.add(record)
    db.flush()
    return record
