"""Add response cache config columns to workspaces.

Revision ID: ws20001
Revises: ws19001
Create Date: 2026-04-05

Gap 3: Workspace-level response cache configuration.
Adds cache_enabled (bool, default false) and cache_ttl_seconds (int, default 3600).
Both columns are additive with DEFAULT values — safe for zero-downtime deployment.
"""

from alembic import op
import sqlalchemy as sa


revision = "ws20001"
down_revision = "ws19001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column(
            "cache_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "workspaces",
        sa.Column(
            "cache_ttl_seconds",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("3600"),
        ),
    )


def downgrade() -> None:
    op.drop_column("workspaces", "cache_ttl_seconds")
    op.drop_column("workspaces", "cache_enabled")
