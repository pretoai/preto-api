"""Purge active recommendations with legacy types (March 2026 rules update)

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8
Create Date: 2026-03-16 00:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c4d5e6f7a8b9'
down_revision: str | None = 'b3c4d5e6f7a8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        DELETE FROM recommendations
        WHERE status = 'active'
          AND type IN (
            'context_optimization',
            'caching',
            'prompt_compression',
            'batching',
            'semantic_caching'
          )
    """)


def downgrade() -> None:
    pass  # data loss — non-reversible
