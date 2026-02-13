"""Create stored_provider_keys table with AES-256 encryption.

Revision ID: 009_create_stored_provider_keys
Revises: 008_create_alert_events_table
Create Date: 2024-01-16 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "009_create_stored_provider_keys"
down_revision: Union[str, None] = "008_create_alert_events_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create stored_provider_keys table."""
    op.create_table(
        "stored_provider_keys",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("key_hint", sa.String(length=10), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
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
        "ix_stored_provider_keys_workspace_id",
        "stored_provider_keys",
        ["workspace_id"],
    )
    op.create_index(
        "ix_stored_provider_keys_provider",
        "stored_provider_keys",
        ["provider"],
    )


def downgrade() -> None:
    """Drop stored_provider_keys table."""
    op.drop_index("ix_stored_provider_keys_provider")
    op.drop_index("ix_stored_provider_keys_workspace_id")
    op.drop_table("stored_provider_keys")
