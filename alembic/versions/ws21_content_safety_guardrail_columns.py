"""Gap 5: Add content safety columns to guardrail_configs.

Adds toxicity_detection_enabled, injection_detection_enabled, and guardrail_mode
to the guardrail_configs table. These columns were implemented in service/API code
but the DB migration was missing.

All columns are nullable / have safe defaults — zero-downtime deployment safe.

Revision ID: ws21001
Revises: ws20001
Create Date: 2026-04-06
"""

from alembic import op
import sqlalchemy as sa

revision = "ws21001"
down_revision = "ws20001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "guardrail_configs",
        sa.Column(
            "toxicity_detection_enabled",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.add_column(
        "guardrail_configs",
        sa.Column(
            "injection_detection_enabled",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.add_column(
        "guardrail_configs",
        sa.Column(
            "guardrail_mode",
            sa.String(length=20),
            nullable=False,
            server_default="observe",
            comment="observe | enforce — whether flagged content is logged-only or blocked",
        ),
    )


def downgrade() -> None:
    op.drop_column("guardrail_configs", "guardrail_mode")
    op.drop_column("guardrail_configs", "injection_detection_enabled")
    op.drop_column("guardrail_configs", "toxicity_detection_enabled")
