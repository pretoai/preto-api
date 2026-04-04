"""Add Gemini model equivalences.

Adds cross-provider equivalence mappings between OpenAI/Anthropic models
and their Gemini counterparts, used by the cross-provider savings recommendation
rule and Phase 2 cost comparison features.

Revision ID: ws17001
Revises: ws16001
Create Date: 2026-04-04 00:00:00.000000
"""

from alembic import op

revision = "ws17001"
down_revision = "ws16001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        INSERT INTO model_equivalences (from_model, from_provider, to_model, to_provider, savings_pct, note)
        VALUES
        ('gpt-4o', 'openai', 'gemini-2.5-pro', 'gemini', 50,
         'Both are premium production models. Gemini Pro ~50%% cheaper for comparable tasks.'),
        ('gpt-4o-mini', 'openai', 'gemini-2.5-flash', 'gemini', 85,
         'Mid-tier equivalents. Gemini Flash is ~85%% cheaper than GPT-4o-mini.'),
        ('gpt-3.5-turbo', 'openai', 'gemini-2.5-flash-lite', 'gemini', 90,
         'Budget tier. Gemini Flash-Lite is ~90%% cheaper and more capable.'),
        ('claude-sonnet-4-6', 'anthropic', 'gemini-2.5-pro', 'gemini', 58,
         'Gemini 2.5 Pro comparable for most tasks at significantly lower cost.'),
        ('claude-haiku-4-5', 'anthropic', 'gemini-2.5-flash', 'gemini', 70,
         'Gemini Flash is cheaper than Haiku for most extraction/classification tasks.')
        ON CONFLICT ON CONSTRAINT uq_model_equivalence DO NOTHING
    """)


def downgrade():
    op.execute("""
        DELETE FROM model_equivalences
        WHERE to_provider = 'gemini'
    """)
