import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.db.tables import ProviderRecordORM
from app.models.provider import ProviderRecord


def load_providers_from_seed(session: Session) -> int:
    seed_path = Path(__file__).resolve().parents[3] / "data" / "providers.json"
    providers = json.loads(seed_path.read_text(encoding="utf-8"))
    provider_ids = [entry["id"] for entry in providers]
    existing = {
        row.id: row
        for row in session.query(ProviderRecordORM)
        .filter(ProviderRecordORM.id.in_(provider_ids))
        .all()
    }

    refreshed_count = 0
    for entry in providers:
        provider = ProviderRecord.model_validate(entry)
        row = existing.get(provider.id)
        if row is None:
            row = ProviderRecordORM(id=provider.id)
            session.add(row)
        row.name = provider.name
        row.provider_type = provider.provider_type
        row.payload_json = provider.model_dump(mode="json")
        row.verification_status = "demo"
        row.is_active = True
        row.contact_json = None
        refreshed_count += 1
    session.flush()
    return refreshed_count


def list_provider_records(
    session: Session,
    *,
    include_demo: bool = False,
) -> list[ProviderRecord]:
    query = session.query(ProviderRecordORM).filter_by(is_active=True)
    if include_demo:
        query = query.filter(ProviderRecordORM.verification_status.in_(("verified", "demo")))
    else:
        query = query.filter_by(verification_status="verified")
    rows = query.all()
    return [ProviderRecord.model_validate(row.payload_json) for row in rows]
