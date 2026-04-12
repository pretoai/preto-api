"""merge_dev_and_ws_heads

Revision ID: f60899694cac
Revises: dev08_dev_rule_seed_p2_p3, ws22001
Create Date: 2026-04-12 14:31:17.206103

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f60899694cac'
down_revision: Union[str, None] = ('dev08_dev_rule_seed_p2_p3', 'ws22001')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
