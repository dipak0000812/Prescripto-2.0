"""Add opt-in encrypted family profiles and OTP resume tokens.

Revision ID: f4b3c2a198de
Revises: d93f1c2a7b60, a4c3917b9d21
Create Date: 2026-03-19
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f4b3c2a198de"
down_revision: str | Sequence[str] | None = (
    "d93f1c2a7b60",
    "a4c3917b9d21",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "saved_family_profiles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("phone_lookup_hash", sa.String(length=64), nullable=False),
        sa.Column("encrypted_profile", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("phone_lookup_hash"),
    )
    op.create_index(
        "ix_saved_family_profiles_expires_at",
        "saved_family_profiles",
        ["expires_at"],
    )
    op.create_table(
        "family_profile_verifications",
        sa.Column("phone_lookup_hash", sa.String(length=64), primary_key=True),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_count", sa.Integer(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "family_profile_resume_tokens",
        sa.Column("token_hash", sa.String(length=64), primary_key=True),
        sa.Column("phone_lookup_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_family_profile_resume_tokens_phone_lookup_hash",
        "family_profile_resume_tokens",
        ["phone_lookup_hash"],
    )
    op.create_index(
        "ix_family_profile_resume_tokens_expires_at",
        "family_profile_resume_tokens",
        ["expires_at"],
    )
    op.create_table(
        "notification_outbox",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("recipient", sa.String(length=320), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("text_body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_notification_outbox_status",
        "notification_outbox",
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_notification_outbox_status", table_name="notification_outbox")
    op.drop_table("notification_outbox")
    op.drop_index(
        "ix_family_profile_resume_tokens_expires_at",
        table_name="family_profile_resume_tokens",
    )
    op.drop_index(
        "ix_family_profile_resume_tokens_phone_lookup_hash",
        table_name="family_profile_resume_tokens",
    )
    op.drop_table("family_profile_resume_tokens")
    op.drop_table("family_profile_verifications")
    op.drop_index("ix_saved_family_profiles_expires_at", table_name="saved_family_profiles")
    op.drop_table("saved_family_profiles")
