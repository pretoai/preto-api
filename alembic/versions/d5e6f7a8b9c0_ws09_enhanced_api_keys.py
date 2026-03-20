"""WS09: Enhanced API keys - add budget, TPM, RPM, allowed_models to preto_api_keys

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-03-21 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5e6f7a8b9c0"
down_revision: str | None = "c4d5e6f7a8b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add per-key budget, rate limits, and model restrictions to preto_api_keys
    op.add_column(
        "preto_api_keys",
        sa.Column("monthly_budget_usd", sa.Numeric(10, 2), nullable=True),
    )
    op.add_column(
        "preto_api_keys",
        sa.Column("tpm_limit", sa.Integer(), nullable=True),
    )
    op.add_column(
        "preto_api_keys",
        sa.Column("rpm_limit", sa.Integer(), nullable=True),
    )
    op.add_column(
        "preto_api_keys",
        sa.Column("allowed_models", sa.JSON(), nullable=True),
    )
    op.add_column(
        "preto_api_keys",
        sa.Column(
            "team_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("preto_api_keys", "team_id")
    op.drop_column("preto_api_keys", "allowed_models")
    op.drop_column("preto_api_keys", "rpm_limit")
    op.drop_column("preto_api_keys", "tpm_limit")
    op.drop_column("preto_api_keys", "monthly_budget_usd")
