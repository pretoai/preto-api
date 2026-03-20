"""Merge WS5 and WS6 migration branches

Revision ID: 9915b3528b3c
Revises: ws05001, ws06001
Create Date: 2026-03-21 04:18:07.755787

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9915b3528b3c'
down_revision: Union[str, None] = ('ws05001', 'ws06001')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
