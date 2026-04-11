"""add weekly_digests table

Revision ID: dev04_weekly_digests
Revises: dev03_dev_recommendations
Create Date: 2026-04-11

Stores generated weekly digest data for developer users. One row per
(workspace, user, week_start). Unique constraint prevents duplicate digests.
The `digest_data` JSONB column holds the full serialised payload so the
dashboard can render historical digests without re-querying ClickHouse.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "dev04_weekly_digests"
down_revision = "dev03_dev_recommendations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weekly_digests",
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

        # Week boundaries (inclusive)
        sa.Column("week_start", sa.Date, nullable=False),
        sa.Column("week_end", sa.Date, nullable=False),

        # Summary metrics (denormalised for fast dashboard queries)
        sa.Column("total_sessions", sa.Integer, nullable=False, server_default="0"),
        sa.Column("total_turns", sa.Integer, nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("total_cost_usd", sa.Numeric(10, 4), nullable=False, server_default="0"),

        # Breakdowns stored as JSONB
        # tool_breakdown: {"claude_code": {"sessions": 12, "tokens": 340000, "cost_usd": 8.40}, ...}
        sa.Column("tool_breakdown", JSONB, nullable=False, server_default="{}"),
        # model_breakdown: {"claude-sonnet-4-6": {"tokens": 200000, "cost_usd": 5.00}, ...}
        sa.Column("model_breakdown", JSONB, nullable=False, server_default="{}"),

        # Top recommendations (list of recommendation IDs + summaries for this week)
        sa.Column("top_recommendations", JSONB, nullable=False, server_default="[]"),

        # Quota / plan status snapshot
        sa.Column("quota_status", JSONB, nullable=False, server_default="{}"),

        # Week-over-week comparison (null on first digest)
        sa.Column("wow_change_pct", sa.Numeric(6, 2), nullable=True),

        # Full serialised digest payload for rendering without re-querying
        sa.Column("digest_data", JSONB, nullable=False, server_default="{}"),

        # Email delivery
        sa.Column("email_sent", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True),

        # Timestamps
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_index("idx_weekly_digests_user", "weekly_digests", ["workspace_id", "user_id", "week_start"])

    # Prevent duplicate digests for the same week
    op.create_unique_constraint(
        "uq_weekly_digest_user_week",
        "weekly_digests",
        ["workspace_id", "user_id", "week_start"],
    )


def downgrade() -> None:
    op.drop_table("weekly_digests")
