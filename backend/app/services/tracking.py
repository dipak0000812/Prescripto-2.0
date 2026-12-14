import secrets

from sqlalchemy.orm import Session

from app.db.tables import ReferralRecordORM

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_unique_tracking_code(db: Session) -> str:
    """Generate a unique human-friendly referral tracking code."""
    for _ in range(16):
        candidate = "ZNK-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
        exists = db.query(ReferralRecordORM.id).filter_by(tracking_code=candidate).first()
        if exists is None:
            return candidate
    raise RuntimeError("Unable to generate a unique tracking code")
