"""Add partial unique index on recommendations for active/snoozed status.

Prevents duplicate active or snoozed recommendations per workspace+type+title.
Fixes RC-01 (Celery retry duplicates) and RC-10 (semantic clustering overlap).

Revision ID: g8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-03-23
"""

from alembic import op


# revision identifiers, used by Alembic.
revision = "g8b9c0d1e2f3"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # First, clean up any existing duplicates before adding the constraint.
    # Keep the most recently created row for each (workspace_id, type, title)
    # where status is active or snoozed.
    op.execute("""
        DELETE FROM recommendations r1
        USING recommendations r2
        WHERE r1.workspace_id = r2.workspace_id
          AND r1.type = r2.type
          AND r1.title = r2.title
          AND r1.status IN ('active', 'snoozed')
          AND r2.status IN ('active', 'snoozed')
          AND r1.id < r2.id
    """)

    # Add partial unique index
    op.create_index(
        "uq_recommendation_active",
        "recommendations",
        ["workspace_id", "type", "title"],
        unique=True,
        postgresql_where="status IN ('active', 'snoozed')",
    )


def downgrade() -> None:
    op.drop_index("uq_recommendation_active", table_name="recommendations")
