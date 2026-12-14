"""Add audit_log, referral tracking codes, provider links, and dashboard indexes.

Revision ID: a1b2c3d4e5f6
Revises: f9a2c4d8e1b0
Create Date: 2026-12-14
"""

import secrets
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "f9a2c4d8e1b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _new_tracking_code() -> str:
    return "ZNK-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


def upgrade() -> None:
    op.add_column("providers", sa.Column("user_id", sa.String(length=255), nullable=True))
    op.add_column("providers", sa.Column("application_id", sa.String(length=36), nullable=True))
    op.add_column("providers", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_providers_user_id", "providers", ["user_id"], unique=False)
    op.create_index("ix_providers_application_id", "providers", ["application_id"], unique=False)
    op.create_index(
        "ix_providers_verification_status",
        "providers",
        ["verification_status"],
        unique=False,
    )
    op.create_index("ix_providers_is_active", "providers", ["is_active"], unique=False)

    op.create_index(
        "ix_provider_applications_created_at",
        "provider_applications",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_provider_applications_status_created_at",
        "provider_applications",
        ["status", "created_at"],
        unique=False,
    )

    op.add_column("referrals", sa.Column("tracking_code", sa.String(length=24), nullable=True))
    op.add_column(
        "referrals", sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_referrals_tracking_code", "referrals", ["tracking_code"], unique=True)
    op.create_index("ix_referrals_status", "referrals", ["status"], unique=False)
    op.create_index("ix_referrals_created_at", "referrals", ["created_at"], unique=False)
    op.create_index("ix_referrals_provider_id", "referrals", ["provider_id"], unique=False)
    op.create_index(
        "ix_referrals_status_created_at",
        "referrals",
        ["status", "created_at"],
        unique=False,
    )

    op.create_index("ix_users_created_at", "users", ["created_at"], unique=False)

    op.create_table(
        "audit_log",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("actor_id", sa.String(length=255), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_actor_id", "audit_log", ["actor_id"], unique=False)
    op.create_index("ix_audit_log_action", "audit_log", ["action"], unique=False)
    op.create_index("ix_audit_log_target_type", "audit_log", ["target_type"], unique=False)
    op.create_index("ix_audit_log_target_id", "audit_log", ["target_id"], unique=False)
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"], unique=False)
    op.create_index(
        "ix_audit_log_target_type_id",
        "audit_log",
        ["target_type", "target_id"],
        unique=False,
    )

    # Backfill provider ownership and existing referral tracking codes.
    connection = op.get_bind()
    app_rows = connection.execute(
        sa.text(
            "SELECT id, auth0_subject, provider_id, created_at FROM provider_applications "
            "WHERE status = 'approved' AND provider_id IS NOT NULL"
        )
    ).fetchall()
    for app_id, subject, provider_id, created_at in app_rows:
        connection.execute(
            sa.text(
                "UPDATE providers SET user_id = :uid, application_id = :aid, "
                "created_at = COALESCE(created_at, :cat) WHERE id = :pid"
            ),
            {"uid": subject, "aid": app_id, "cat": created_at, "pid": provider_id},
        )

    referral_rows = connection.execute(
        sa.text("SELECT id FROM referrals WHERE tracking_code IS NULL")
    ).fetchall()
    used_codes: set[str] = set()
    for (referral_id,) in referral_rows:
        code = _new_tracking_code()
        while code in used_codes:
            code = _new_tracking_code()
        used_codes.add(code)
        connection.execute(
            sa.text("UPDATE referrals SET tracking_code = :code WHERE id = :rid"),
            {"code": code, "rid": referral_id},
        )


def downgrade() -> None:
    op.drop_index("ix_audit_log_target_type_id", table_name="audit_log")
    op.drop_index("ix_audit_log_created_at", table_name="audit_log")
    op.drop_index("ix_audit_log_target_id", table_name="audit_log")
    op.drop_index("ix_audit_log_target_type", table_name="audit_log")
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_index("ix_audit_log_actor_id", table_name="audit_log")
    op.drop_table("audit_log")

    op.drop_index("ix_users_created_at", table_name="users")

    op.drop_index("ix_referrals_status_created_at", table_name="referrals")
    op.drop_index("ix_referrals_provider_id", table_name="referrals")
    op.drop_index("ix_referrals_created_at", table_name="referrals")
    op.drop_index("ix_referrals_status", table_name="referrals")
    op.drop_index("ix_referrals_tracking_code", table_name="referrals")
    with op.batch_alter_table("referrals") as batch_op:
        batch_op.drop_column("responded_at")
        batch_op.drop_column("tracking_code")

    op.drop_index("ix_provider_applications_status_created_at", table_name="provider_applications")
    op.drop_index("ix_provider_applications_created_at", table_name="provider_applications")

    op.drop_index("ix_providers_is_active", table_name="providers")
    op.drop_index("ix_providers_verification_status", table_name="providers")
    op.drop_index("ix_providers_application_id", table_name="providers")
    op.drop_index("ix_providers_user_id", table_name="providers")
    with op.batch_alter_table("providers") as batch_op:
        batch_op.drop_column("created_at")
        batch_op.drop_column("application_id")
        batch_op.drop_column("user_id")
