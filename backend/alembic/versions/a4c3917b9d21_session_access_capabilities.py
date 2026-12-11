"""Add opaque guest-session access capabilities.

Revision ID: a4c3917b9d21
Revises: fc8653b97b8e
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a4c3917b9d21"
down_revision: str | Sequence[str] | None = "fc8653b97b8e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("access_token_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "sessions",
        sa.Column("access_token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sessions", "access_token_expires_at")
    op.drop_column("sessions", "access_token_hash")
