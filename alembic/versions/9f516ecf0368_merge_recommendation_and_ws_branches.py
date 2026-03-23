"""merge_recommendation_and_ws_branches

Revision ID: 9f516ecf0368
Revises: 9915b3528b3c, g8b9c0d1e2f3
Create Date: 2026-03-23 11:09:36.338735

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9f516ecf0368'
down_revision: Union[str, None] = ('9915b3528b3c', 'g8b9c0d1e2f3')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
