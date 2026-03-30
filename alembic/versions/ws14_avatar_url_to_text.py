"""Widen users.avatar_url from VARCHAR(512) to TEXT.

Revision ID: ws14001
Revises: ws13001
Create Date: 2026-03-30 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "ws14001"
down_revision = "ws13001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "avatar_url",
        existing_type=sa.String(512),
        type_=sa.Text(),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "users",
        "avatar_url",
        existing_type=sa.Text(),
        type_=sa.String(512),
        existing_nullable=True,
    )
