"""Phase 1: Add routing, budget enforcement, and savings tables

Revision ID: a1b2c3d4e5f6
Revises: 67800dedb196
Create Date: 2026-03-08 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: str | None = '67800dedb196'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add budget enforcement columns to workspaces
    op.add_column('workspaces', sa.Column('budget_enforcement_mode', sa.String(length=20), nullable=False, server_default='none'))
    op.add_column('workspaces', sa.Column('monthly_spend_cap', sa.Float(), nullable=True))

    # Create routing_configs table
    op.create_table('routing_configs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('workspace_id', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('enabled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('dry_run', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('dry_run_override', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('paused_reason', sa.String(length=255), nullable=True),
        sa.Column('confidence_threshold', sa.Float(), nullable=False, server_default='0.6'),
        sa.Column('mode', sa.String(length=50), nullable=False, server_default='rule_based'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('workspace_id'),
    )
    op.create_index(op.f('ix_routing_configs_workspace_id'), 'routing_configs', ['workspace_id'], unique=True)

    # Create routing_rules table
    op.create_table('routing_rules',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('routing_config_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False, server_default='100'),
        sa.Column('max_tokens', sa.Integer(), nullable=True),
        sa.Column('min_tokens', sa.Integer(), nullable=True),
        sa.Column('target_model', sa.String(length=255), nullable=False),
        sa.Column('target_provider', sa.String(length=50), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('is_builtin', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['routing_config_id'], ['routing_configs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_routing_rules_routing_config_id'), 'routing_rules', ['routing_config_id'], unique=False)

    # Create daily_savings table
    op.create_table('daily_savings',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('workspace_id', sa.Integer(), nullable=False),
        sa.Column('savings_date', sa.Date(), nullable=False),
        sa.Column('routing_savings_usd', sa.Float(), nullable=False, server_default='0'),
        sa.Column('caching_savings_usd', sa.Float(), nullable=False, server_default='0'),
        sa.Column('recommendation_savings_usd', sa.Float(), nullable=False, server_default='0'),
        sa.Column('total_savings_usd', sa.Float(), nullable=False, server_default='0'),
        sa.Column('source', sa.String(length=50), nullable=False, server_default='aggregation'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_daily_savings_workspace_id'), 'daily_savings', ['workspace_id'], unique=False)
    op.create_index('ix_daily_savings_workspace_date', 'daily_savings', ['workspace_id', 'savings_date'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_daily_savings_workspace_date', table_name='daily_savings')
    op.drop_index(op.f('ix_daily_savings_workspace_id'), table_name='daily_savings')
    op.drop_table('daily_savings')
    op.drop_index(op.f('ix_routing_rules_routing_config_id'), table_name='routing_rules')
    op.drop_table('routing_rules')
    op.drop_index(op.f('ix_routing_configs_workspace_id'), table_name='routing_configs')
    op.drop_table('routing_configs')
    op.drop_column('workspaces', 'monthly_spend_cap')
    op.drop_column('workspaces', 'budget_enforcement_mode')
