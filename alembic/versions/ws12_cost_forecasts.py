"""Add cost_forecasts table and is_ml_enhanced to recommendations.

Revision ID: ws12001
Revises: 9f516ecf0368
Create Date: 2026-03-25 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = "ws12001"
down_revision = "9f516ecf0368"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cost_forecasts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("forecast_date", sa.Date(), nullable=False),
        sa.Column("predicted_usd", sa.Float(), nullable=False),
        sa.Column("lower_usd", sa.Float(), nullable=True),
        sa.Column("upper_usd", sa.Float(), nullable=True),
        sa.Column("actual_usd", sa.Float(), nullable=True),
        sa.Column("error_pct", sa.Float(), nullable=True),
        sa.UniqueConstraint(
            "workspace_id", "generated_at", "forecast_date",
            name="uq_cost_forecast_ws_generated_date",
        ),
    )
    op.create_index(
        "ix_cost_forecasts_workspace_forecast_date",
        "cost_forecasts",
        ["workspace_id", "forecast_date"],
    )

    # Add is_ml_enhanced to recommendations
    op.add_column(
        "recommendations",
        sa.Column("is_ml_enhanced", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade():
    op.drop_column("recommendations", "is_ml_enhanced")
    op.drop_index("ix_cost_forecasts_workspace_forecast_date", table_name="cost_forecasts")
    op.drop_table("cost_forecasts")
