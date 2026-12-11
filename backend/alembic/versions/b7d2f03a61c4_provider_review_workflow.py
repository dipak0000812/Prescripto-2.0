"""Add provider application and verification workflow.

Revision ID: b7d2f03a61c4
Revises: a4c3917b9d21
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b7d2f03a61c4"
down_revision: str | Sequence[str] | None = "a4c3917b9d21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "providers",
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
    )
    op.add_column(
        "providers",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "providers",
        sa.Column("contact_json", sa.JSON(), nullable=True),
    )
    op.add_column(
        "providers",
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "providers",
        sa.Column("verified_by", sa.String(length=255), nullable=True),
    )
    op.create_table(
        "provider_applications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("auth0_subject", sa.String(length=255), nullable=False),
        sa.Column("organization_name", sa.String(length=255), nullable=False),
        sa.Column("contact_name", sa.String(length=255), nullable=False),
        sa.Column("contact_email", sa.String(length=320), nullable=False),
        sa.Column("contact_phone", sa.String(length=32), nullable=False),
        sa.Column("website", sa.String(length=500), nullable=True),
        sa.Column("license_number", sa.String(length=128), nullable=False),
        sa.Column("license_authority", sa.String(length=255), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_provider_applications_auth0_subject"),
        "provider_applications",
        ["auth0_subject"],
        unique=False,
    )
    op.create_index(
        op.f("ix_provider_applications_status"),
        "provider_applications",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_provider_applications_provider_id"),
        "provider_applications",
        ["provider_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_provider_applications_provider_id"), table_name="provider_applications")
    op.drop_index(op.f("ix_provider_applications_status"), table_name="provider_applications")
    op.drop_index(
        op.f("ix_provider_applications_auth0_subject"),
        table_name="provider_applications",
    )
    op.drop_table("provider_applications")
    op.drop_column("providers", "verified_by")
    op.drop_column("providers", "verified_at")
    op.drop_column("providers", "contact_json")
    op.drop_column("providers", "is_active")
    op.drop_column("providers", "verification_status")
