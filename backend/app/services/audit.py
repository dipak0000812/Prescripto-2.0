from typing import Any

from sqlalchemy.orm import Session

from app.db.tables import AuditLogRecordORM


def record_audit_event(
    db: Session,
    *,
    actor_id: str,
    action: str,
    target_type: str,
    target_id: str,
    notes: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLogRecordORM:
    """Persist an immutable audit log record for administrative and provider decisions."""
    entry = AuditLogRecordORM(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        notes=notes,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry
