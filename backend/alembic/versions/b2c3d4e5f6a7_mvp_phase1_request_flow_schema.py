"""Add MVP Phase 1 request flow schema, capacity, events, complaints, and waitlists.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-14
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTOR_ROLE_MAP = {
    "family": "patient",
    "patient": "patient",
    "provider": "provider",
    "staff": "staff",
    "admin": "admin",
}


def _extract_year(raw_value: object) -> int:
    if isinstance(raw_value, datetime):
        return raw_value.year
    if isinstance(raw_value, str):
        try:
            return datetime.fromisoformat(raw_value.replace("Z", "+00:00")).year
        except ValueError:
            pass
    return datetime.now(UTC).year


def upgrade() -> None:
    op.add_column(
        "providers",
        sa.Column("capacity", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("providers", sa.Column("bio", sa.Text(), nullable=True))
    op.add_column("providers", sa.Column("service_areas_json", sa.JSON(), nullable=True))

    op.add_column("referrals", sa.Column("request_code", sa.String(length=24), nullable=True))
    op.add_column("referrals", sa.Column("care_start_date", sa.Date(), nullable=True))
    op.add_column("referrals", sa.Column("care_end_date", sa.Date(), nullable=True))
    op.add_column("referrals", sa.Column("care_summary", sa.Text(), nullable=True))
    op.add_column("referrals", sa.Column("patient_name", sa.String(length=255), nullable=True))
    op.add_column("referrals", sa.Column("patient_phone", sa.String(length=32), nullable=True))
    op.add_column("referrals", sa.Column("patient_email", sa.String(length=320), nullable=True))
    op.add_column(
        "referrals", sa.Column("seen_by_admin_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "referrals", sa.Column("admin_decided_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("referrals", sa.Column("admin_decision_reason", sa.Text(), nullable=True))
    op.add_column(
        "referrals", sa.Column("seen_by_provider_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "referrals", sa.Column("flagged_overdue_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_referrals_request_code", "referrals", ["request_code"], unique=True)
    op.create_index("ix_referrals_care_start_date", "referrals", ["care_start_date"], unique=False)
    op.create_index("ix_referrals_care_end_date", "referrals", ["care_end_date"], unique=False)
    op.create_index(
        "ix_referrals_provider_dates_status",
        "referrals",
        ["provider_id", "status", "care_start_date", "care_end_date"],
        unique=False,
    )

    op.add_column("referral_events", sa.Column("actor_role", sa.String(length=32), nullable=True))
    op.add_column(
        "in_app_notifications",
        sa.Column("recipient_role", sa.String(length=32), nullable=True),
    )

    op.create_table(
        "request_code_sequences",
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("last_value", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("year"),
    )

    op.create_table(
        "complaints",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("referral_id", sa.String(length=36), nullable=False),
        sa.Column("user_subject", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.String(length=255), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reassigned_provider_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["referral_id"], ["referrals.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_complaints_referral_id", "complaints", ["referral_id"], unique=False)
    op.create_index("ix_complaints_user_subject", "complaints", ["user_subject"], unique=False)
    op.create_index("ix_complaints_status", "complaints", ["status"], unique=False)
    op.create_index("ix_complaints_created_at", "complaints", ["created_at"], unique=False)
    op.create_index(
        "ix_complaints_status_created_at", "complaints", ["status", "created_at"], unique=False
    )

    op.create_table(
        "waitlists",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("user_subject", sa.String(length=255), nullable=False),
        sa.Column("referral_id", sa.String(length=36), nullable=True),
        sa.Column("care_start_date", sa.Date(), nullable=True),
        sa.Column("care_end_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="waiting"),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["referral_id"], ["referrals.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_waitlists_provider_id", "waitlists", ["provider_id"], unique=False)
    op.create_index("ix_waitlists_user_subject", "waitlists", ["user_subject"], unique=False)
    op.create_index("ix_waitlists_referral_id", "waitlists", ["referral_id"], unique=False)
    op.create_index("ix_waitlists_status", "waitlists", ["status"], unique=False)
    op.create_index("ix_waitlists_created_at", "waitlists", ["created_at"], unique=False)
    op.create_index(
        "ix_waitlists_provider_status_created",
        "waitlists",
        ["provider_id", "status", "created_at"],
        unique=False,
    )

    # Backfill existing referrals with permanent ZK-YYYY-NNNNNN request codes.
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, created_at FROM referrals WHERE request_code IS NULL "
            "ORDER BY created_at ASC"
        )
    ).fetchall()
    per_year: dict[int, int] = {}
    for referral_id, created_at in rows:
        yr = _extract_year(created_at)
        seq = per_year.get(yr, 0) + 1
        per_year[yr] = seq
        code = f"ZK-{yr}-{seq:06d}"
        connection.execute(
            sa.text("UPDATE referrals SET request_code = :code WHERE id = :rid"),
            {"code": code, "rid": referral_id},
        )
    for yr, max_seq in per_year.items():
        connection.execute(
            sa.text(
                "INSERT INTO request_code_sequences (year, last_value) VALUES (:yr, :val) "
                "ON CONFLICT (year) DO UPDATE SET last_value = "
                "CASE WHEN request_code_sequences.last_value > :val "
                "THEN request_code_sequences.last_value ELSE :val END"
            ),
            {"yr": yr, "val": max_seq},
        )

    event_rows = connection.execute(
        sa.text("SELECT id, actor_type FROM referral_events WHERE actor_role IS NULL")
    ).fetchall()
    for event_id, actor_type in event_rows:
        mapped = _ACTOR_ROLE_MAP.get(str(actor_type or "").lower(), str(actor_type or "system"))
        connection.execute(
            sa.text("UPDATE referral_events SET actor_role = :role WHERE id = :eid"),
            {"role": mapped, "eid": event_id},
        )


def downgrade() -> None:
    op.drop_index("ix_waitlists_provider_status_created", table_name="waitlists")
    op.drop_index("ix_waitlists_created_at", table_name="waitlists")
    op.drop_index("ix_waitlists_status", table_name="waitlists")
    op.drop_index("ix_waitlists_referral_id", table_name="waitlists")
    op.drop_index("ix_waitlists_user_subject", table_name="waitlists")
    op.drop_index("ix_waitlists_provider_id", table_name="waitlists")
    op.drop_table("waitlists")

    op.drop_index("ix_complaints_status_created_at", table_name="complaints")
    op.drop_index("ix_complaints_created_at", table_name="complaints")
    op.drop_index("ix_complaints_status", table_name="complaints")
    op.drop_index("ix_complaints_user_subject", table_name="complaints")
    op.drop_index("ix_complaints_referral_id", table_name="complaints")
    op.drop_table("complaints")

    op.drop_table("request_code_sequences")

    with op.batch_alter_table("in_app_notifications") as batch_op:
        batch_op.drop_column("recipient_role")

    with op.batch_alter_table("referral_events") as batch_op:
        batch_op.drop_column("actor_role")

    op.drop_index("ix_referrals_provider_dates_status", table_name="referrals")
    op.drop_index("ix_referrals_care_end_date", table_name="referrals")
    op.drop_index("ix_referrals_care_start_date", table_name="referrals")
    op.drop_index("ix_referrals_request_code", table_name="referrals")
    with op.batch_alter_table("referrals") as batch_op:
        batch_op.drop_column("flagged_overdue_at")
        batch_op.drop_column("seen_by_provider_at")
        batch_op.drop_column("admin_decision_reason")
        batch_op.drop_column("admin_decided_at")
        batch_op.drop_column("seen_by_admin_at")
        batch_op.drop_column("patient_email")
        batch_op.drop_column("patient_phone")
        batch_op.drop_column("patient_name")
        batch_op.drop_column("care_summary")
        batch_op.drop_column("care_end_date")
        batch_op.drop_column("care_start_date")
        batch_op.drop_column("request_code")

    with op.batch_alter_table("providers") as batch_op:
        batch_op.drop_column("service_areas_json")
        batch_op.drop_column("bio")
        batch_op.drop_column("capacity")
