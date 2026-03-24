"""Add model_equivalences table.

Revision ID: ws13001
Revises: ws12001
Create Date: 2026-03-25 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "ws13001"
down_revision = "ws12001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "model_equivalences",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("from_model", sa.String(100), nullable=False),
        sa.Column("from_provider", sa.String(50), nullable=False),
        sa.Column("to_model", sa.String(100), nullable=False),
        sa.Column("to_provider", sa.String(50), nullable=False),
        sa.Column("savings_pct", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "from_model", "from_provider", "to_model", "to_provider",
            name="uq_model_equivalence",
        ),
    )

    # Seed with current hardcoded equivalences
    op.execute("""
        INSERT INTO model_equivalences (from_model, from_provider, to_model, to_provider, savings_pct, note) VALUES
        ('gpt-4o', 'openai', 'claude-3-5-sonnet', 'anthropic', 20, 'Comparable quality for most tasks'),
        ('claude-3-opus', 'anthropic', 'gpt-4o', 'openai', 60, 'GPT-4o is significantly cheaper with similar quality'),
        ('gpt-4-turbo', 'openai', 'claude-3-5-sonnet', 'anthropic', 25, 'Newer Anthropic model at lower cost'),
        ('gpt-4', 'openai', 'claude-3-sonnet', 'anthropic', 30, 'Claude 3 Sonnet is cheaper for comparable tasks')
    """)


def downgrade():
    op.drop_table("model_equivalences")
