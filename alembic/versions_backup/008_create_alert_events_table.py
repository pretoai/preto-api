"""Create alert_events table with acknowledged field (Gap #4).

Revision ID: 008_create_alert_events
Revises: 007_create_alert_rules
Create Date: 2024-01-15 11:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "008_create_alert_events"
down_revision: Union[str, None] = "007_create_alert_rules"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create alert_events table with acknowledged field for notification bell (Gap #4)."""
    op.create_table(
        "alert_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("alert_rule_id", sa.Integer(), nullable=True),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False, server_default="info"),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("event_data", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "channels_notified",
            postgresql.JSON(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::json"),
        ),
        # Gap #4 - Acknowledged fields for notification bell
        sa.Column("acknowledged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by_user_id", sa.Integer(), nullable=True),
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
            ["alert_rule_id"],
            ["alert_rules.id"],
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
        "ix_alert_events_workspace_id",
        "alert_events",
        ["workspace_id"],
    )
    op.create_index(
        "ix_alert_events_alert_rule_id",
        "alert_events",
        ["alert_rule_id"],
    )
    op.create_index(
        "ix_alert_events_type",
        "alert_events",
        ["type"],
    )
    # Gap #4 - Index for efficient unread count queries
    op.create_index(
        "ix_alert_events_workspace_acknowledged",
        "alert_events",
        ["workspace_id", "acknowledged"],
    )


def downgrade() -> None:
    """Drop alert_events table."""
    op.drop_index("ix_alert_events_workspace_acknowledged")
    op.drop_index("ix_alert_events_type")
    op.drop_index("ix_alert_events_alert_rule_id")
    op.drop_index("ix_alert_events_workspace_id")
    op.drop_table("alert_events")
