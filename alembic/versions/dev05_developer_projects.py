"""add developer_projects table

Revision ID: dev05_developer_projects
Revises: dev04_weekly_digests
Create Date: 2026-04-11

Tracks distinct coding projects per workspace, identified by the SHA-256 hash
of the project directory path sent by the daemon.  Upserted on every
session-summary ingest so the dashboard can show per-project stats.
"""

from alembic import op
import sqlalchemy as sa

revision = "dev05_developer_projects"
down_revision = "dev04_weekly_digests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "developer_projects",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "workspace_id",
            sa.Integer,
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("project_hash", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("tool_name", sa.String(20), nullable=False, server_default=""),
        sa.Column(
            "first_seen_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(),
        ),
        sa.Column(
            "last_seen_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.func.now(),
        ),
        sa.Column("session_count", sa.Integer, server_default="0"),
        sa.Column("total_tokens", sa.BigInteger, server_default="0"),
        sa.UniqueConstraint(
            "workspace_id", "project_hash", name="uq_dev_projects_ws_hash"
        ),
    )
    op.create_index(
        "idx_dev_projects_workspace",
        "developer_projects",
        ["workspace_id"],
    )


def downgrade() -> None:
    op.drop_index("idx_dev_projects_workspace", table_name="developer_projects")
    op.drop_table("developer_projects")
