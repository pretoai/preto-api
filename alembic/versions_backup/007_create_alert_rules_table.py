"""Create alert_rules table.

Revision ID: 007_create_alert_rules
Revises: 006_create_recommendations_table
Create Date: 2024-01-15 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "007_create_alert_rules"
down_revision: Union[str, None] = "006_create_recommendations_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create alert_rules table."""
    op.create_table(
        "alert_rules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("threshold_config", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("channels", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("email_recipients", postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column("slack_webhook_url", sa.String(length=512), nullable=True),
        sa.Column("webhook_url", sa.String(length=512), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("cooldown_minutes", sa.Integer(), nullable=False, server_default=sa.text("60")),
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
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    # Indexes
    op.create_index(
        "ix_alert_rules_workspace_id",
        "alert_rules",
        ["workspace_id"],
    )
    op.create_index(
        "ix_alert_rules_type",
        "alert_rules",
        ["type"],
    )


def downgrade() -> None:
    """Drop alert_rules table."""
    op.drop_index("ix_alert_rules_type")
    op.drop_index("ix_alert_rules_workspace_id")
    op.drop_table("alert_rules")
