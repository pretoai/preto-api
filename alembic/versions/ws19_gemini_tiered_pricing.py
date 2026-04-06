"""Gap 3.2: Gemini context-length tiered pricing columns.

Adds long_context_* columns to model_pricing_registry for models that charge
2x the standard rate when input exceeds a token threshold (e.g. Gemini 2.5 Pro/Flash
above 200K tokens).

All columns are nullable with no default — NULL means no tiering applies.

Revision ID: ws19001
Revises: ws18001
Create Date: 2026-04-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "ws19001"
down_revision = "ws18001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_pricing_registry",
        sa.Column("long_context_input_cost_per_m", sa.Float(), nullable=True),
    )
    op.add_column(
        "model_pricing_registry",
        sa.Column("long_context_output_cost_per_m", sa.Float(), nullable=True),
    )
    op.add_column(
        "model_pricing_registry",
        sa.Column("long_context_threshold_tokens", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("model_pricing_registry", "long_context_threshold_tokens")
    op.drop_column("model_pricing_registry", "long_context_output_cost_per_m")
    op.drop_column("model_pricing_registry", "long_context_input_cost_per_m")
