"""Gap 4: Fallback routing tables.

Creates fallback_chains (one per workspace) and fallback_targets (ordered
provider+model list). The proxy reads this config to retry failed requests
on alternate providers.

Revision ID: ws22001
Revises: ws21001
Create Date: 2026-04-06
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "ws22001"
down_revision = "ws21001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fallback_chains",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "max_retries",
            sa.Integer(),
            nullable=False,
            server_default="2",
        ),
        sa.Column(
            "cooldown_ms",
            sa.Integer(),
            nullable=False,
            server_default="100",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("workspace_id", name="uq_fallback_chains_workspace"),
        sa.CheckConstraint("max_retries BETWEEN 1 AND 5", name="ck_fallback_chains_max_retries"),
        sa.CheckConstraint("cooldown_ms BETWEEN 0 AND 5000", name="ck_fallback_chains_cooldown_ms"),
    )
    op.create_index("ix_fallback_chains_workspace_id", "fallback_chains", ["workspace_id"])

    op.create_table(
        "fallback_targets",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "fallback_chain_id",
            UUID(as_uuid=True),
            sa.ForeignKey("fallback_chains.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "fallback_chain_id", "priority", name="uq_fallback_targets_chain_priority"
        ),
    )
    op.create_index("ix_fallback_targets_chain_id", "fallback_targets", ["fallback_chain_id"])


def downgrade() -> None:
    op.drop_index("ix_fallback_targets_chain_id", table_name="fallback_targets")
    op.drop_table("fallback_targets")
    op.drop_index("ix_fallback_chains_workspace_id", table_name="fallback_chains")
    op.drop_table("fallback_chains")
