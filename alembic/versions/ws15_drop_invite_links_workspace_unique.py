"""Drop unique constraint on invite_links.workspace_id.

The unique constraint prevented creating a second invite link after revoking the first.
Service logic already enforces one active link per workspace — the DB constraint is not needed.

Revision ID: ws15001
Revises: ws14001
Create Date: 2026-03-31 00:00:00.000000
"""

from alembic import op

revision = "ws15001"
down_revision = "ws14001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ix_invite_links_workspace_id", "invite_links", type_="unique")
    # Re-create as a plain index (non-unique) for query performance
    op.create_index("ix_invite_links_workspace_id", "invite_links", ["workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_invite_links_workspace_id", table_name="invite_links")
    op.create_unique_constraint("ix_invite_links_workspace_id", "invite_links", ["workspace_id"])
