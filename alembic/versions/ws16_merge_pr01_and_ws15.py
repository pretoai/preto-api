"""Merge pr01_pricing_registry and ws15001 heads.

Revision ID: ws16001
Revises: pr01_pricing_registry, ws15001
Create Date: 2026-03-31 00:00:00.000000
"""

from alembic import op

revision = "ws16001"
down_revision = ("pr01_pricing_registry", "ws15001")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
