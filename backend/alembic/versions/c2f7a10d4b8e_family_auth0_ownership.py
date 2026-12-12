"""Bind care requests to Auth0 family subjects.

Revision ID: c2f7a10d4b8e
Revises: f4b3c2a198de
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c2f7a10d4b8e"
down_revision: str | Sequence[str] | None = "f4b3c2a198de"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "referrals",
        sa.Column("family_auth0_subject", sa.String(length=255), nullable=True),
    )
    op.create_index(
        op.f("ix_referrals_family_auth0_subject"),
        "referrals",
        ["family_auth0_subject"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_referrals_family_auth0_subject"), table_name="referrals")
    op.drop_column("referrals", "family_auth0_subject")
