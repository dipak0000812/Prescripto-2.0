"""Add user accounts, patient profiles, and in-app notifications.

Revision ID: e8f4a19c2d6b
Revises: c2f7a10d4b8e
Create Date: 2026-03-20
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e8f4a19c2d6b"
down_revision: str | Sequence[str] | None = "c2f7a10d4b8e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("auth0_subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("roles_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("auth0_subject"),
    )
    op.create_table(
        "patient_profiles",
        sa.Column("auth0_subject", sa.String(length=255), nullable=False),
        sa.Column("encrypted_profile", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["auth0_subject"], ["users.auth0_subject"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("auth0_subject"),
    )
    op.create_table(
        "in_app_notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("recipient_subject", sa.String(length=255), nullable=False),
        sa.Column("notification_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_in_app_notifications_recipient_subject"),
        "in_app_notifications",
        ["recipient_subject"],
        unique=False,
    )
    op.create_index(
        op.f("ix_in_app_notifications_created_at"),
        "in_app_notifications",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_in_app_notifications_created_at"),
        table_name="in_app_notifications",
    )
    op.drop_index(
        op.f("ix_in_app_notifications_recipient_subject"),
        table_name="in_app_notifications",
    )
    op.drop_table("in_app_notifications")
    op.drop_table("patient_profiles")
    op.drop_table("users")
