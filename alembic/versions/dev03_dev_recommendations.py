"""add dev_recommendations table

Revision ID: dev03_dev_recommendations
Revises: dev02_dev_recommendation_rules
Create Date: 2026-04-11

Generated developer recommendations — one row per active finding per workspace/user.
Follows the same pattern as the existing `recommendations` table (partial unique index
on active/snoozed status to prevent duplicates).
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import JSONB

revision = "dev03_dev_recommendations"
down_revision = "dev02_dev_recommendation_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dev_recommendations",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),

        # Scope
        sa.Column(
            "workspace_id",
            sa.Integer,
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "rule_id",
            sa.Integer,
            sa.ForeignKey("dev_recommendation_rules.id", ondelete="CASCADE"),
            nullable=False,
        ),

        # Which tool triggered this recommendation
        sa.Column("tool_name", sa.String(50), nullable=False, server_default="''"),

        # Optional session link (if the finding is tied to a specific session)
        sa.Column("session_id", sa.String(255), nullable=True),

        # Detection period
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),

        # Content (denormalised from the rule for immutability)
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, server_default="'medium'"),  # high, medium, low
        sa.Column("estimated_savings_cents_monthly", sa.Integer, nullable=False, server_default="0"),
        sa.Column("estimated_savings_label", sa.String(100), nullable=True),  # e.g. "~30% of weekly credits"

        # Evidence (rule-specific JSON metrics shown on the recommendation card)
        sa.Column("evidence", JSONB, nullable=False, server_default="{}"),

        # Status lifecycle
        sa.Column("status", sa.String(20), nullable=False, server_default="'active'"),  # active, dismissed, snoozed, expired

        # Dismissal
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_by_user_id", sa.Integer, nullable=True),
        sa.Column("dismissal_reason", sa.Text, nullable=True),

        # Snooze
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=True),

        # Expiry
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),

        # Timestamps
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # Index for efficient per-user listing
    op.create_index(
        "idx_dev_recs_user_status",
        "dev_recommendations",
        ["workspace_id", "user_id", "status"],
    )
    op.create_index("idx_dev_recs_workspace", "dev_recommendations", ["workspace_id"])

    # Partial unique index — mirrors the existing `recommendations` table pattern.
    # Prevents duplicate active/snoozed findings for the same (workspace, rule, tool).
    op.create_index(
        "uq_dev_rec_active",
        "dev_recommendations",
        ["workspace_id", "rule_id", "tool_name"],
        unique=True,
        postgresql_where=text("status IN ('active', 'snoozed')"),
    )


def downgrade() -> None:
    op.drop_table("dev_recommendations")
