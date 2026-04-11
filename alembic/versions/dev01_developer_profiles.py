"""add developer_profiles table

Revision ID: dev01_developer_profiles
Revises: pr01_pricing_registry
Create Date: 2026-04-11

Stores per-developer configuration for the preto daemon: connected AI coding tools,
plan types, privacy settings, and daemon heartbeat state. One row per (user, workspace).
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "dev01_developer_profiles"
down_revision = "pr01_pricing_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "developer_profiles",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),

        # Owner — one profile per (user, workspace) pair
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "workspace_id",
            sa.Integer,
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),

        # Connected tools
        # e.g. ["claude_code", "codex"]
        sa.Column("tools_enabled", JSONB, nullable=False, server_default="[]"),

        # Plan types per tool
        # e.g. {"claude_code": "max5", "codex": "api"}
        sa.Column("plan_types", JSONB, nullable=False, server_default="{}"),

        # Billing modes per tool
        # e.g. {"claude_code": "subscription"}
        sa.Column("billing_modes", JSONB, nullable=False, server_default="{}"),

        # Privacy settings
        sa.Column("privacy_send_prompts", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("privacy_send_file_paths", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("privacy_send_commands", sa.Boolean, nullable=False, server_default="true"),

        # Weekly digest
        sa.Column("digest_enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("digest_day_of_week", sa.SmallInteger, nullable=False, server_default="1"),  # 1=Monday

        # Daemon heartbeat
        sa.Column("last_daemon_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("daemon_version", sa.String(50), nullable=True),
        sa.Column("daemon_os", sa.String(50), nullable=True),

        # Onboarding mode — 'developer' shows dev dashboard; 'app' shows existing proxy dashboard
        sa.Column("onboarding_mode", sa.String(20), nullable=False, server_default="'developer'"),
        sa.Column("onboarding_completed", sa.Boolean, nullable=False, server_default="false"),

        # Timestamps
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # Indexes
    op.create_index("idx_dev_profiles_user_id", "developer_profiles", ["user_id"])
    op.create_index("idx_dev_profiles_workspace_id", "developer_profiles", ["workspace_id"])

    # Unique: one profile per user+workspace combination
    op.create_unique_constraint(
        "uq_developer_profiles_user_workspace",
        "developer_profiles",
        ["user_id", "workspace_id"],
    )


def downgrade() -> None:
    op.drop_table("developer_profiles")
