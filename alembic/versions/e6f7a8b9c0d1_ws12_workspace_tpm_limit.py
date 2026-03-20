"""WS12: Add tpm_limit to workspaces for token-based rate limiting

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-03-21 00:00:01.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e6f7a8b9c0d1"
down_revision: str | None = "d5e6f7a8b9c0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column("tpm_limit", sa.Integer(), nullable=True),
    )
    op.add_column(
        "workspaces",
        sa.Column("rpm_limit", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workspaces", "rpm_limit")
    op.drop_column("workspaces", "tpm_limit")
