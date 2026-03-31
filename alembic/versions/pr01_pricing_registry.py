"""add pricing registry tables

Revision ID: pr01_pricing_registry
Revises: a1b2c3d4e5f6
Create Date: 2026-03-31

Three new tables:
- model_pricing_registry: auto-synced from LiteLLM GitHub JSON (~2,600 models)
- pricing_overrides: manual corrections that always win over registry
- pricing_sync_log: audit trail for every sync operation
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision = "pr01_pricing_registry"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── model_pricing_registry ──────────────────────────────────────────────
    op.create_table(
        "model_pricing_registry",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        # LiteLLM-style key used for deduplication on upsert
        sa.Column("litellm_key", sa.String(512), nullable=False),
        sa.Column("provider", sa.String(100), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        # Standard pricing — USD per 1M tokens (LiteLLM per-token × 1_000_000)
        sa.Column("input_price_per_m", sa.Float, nullable=False, server_default="0"),
        sa.Column("output_price_per_m", sa.Float, nullable=False, server_default="0"),
        # TTS character-based pricing (null for token-based models)
        sa.Column("char_price_per_m", sa.Float, nullable=True),
        # Context window
        sa.Column("context_window", sa.Integer, nullable=True),
        sa.Column("max_output_tokens", sa.Integer, nullable=True),
        # Capabilities
        sa.Column("supports_function_calling", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("supports_vision", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("supports_streaming", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("supports_response_schema", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("supports_reasoning", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("supports_prompt_caching", sa.Boolean, nullable=False, server_default="false"),
        # Source metadata
        sa.Column("source_url", sa.String(512), nullable=True),
        sa.Column("litellm_raw", JSONB, nullable=True),
        # Timestamps
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("idx_mpr_litellm_key", "model_pricing_registry", ["litellm_key"], unique=True)
    op.create_index("idx_mpr_provider", "model_pricing_registry", ["provider"])
    op.create_index("idx_mpr_model_name", "model_pricing_registry", ["model_name"])
    op.create_index(
        "idx_pricing_registry_provider_model",
        "model_pricing_registry",
        ["provider", "model_name"],
    )

    # ── pricing_overrides ───────────────────────────────────────────────────
    op.create_table(
        "pricing_overrides",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("provider", sa.String(100), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        # Nullable fields — only non-NULL values override the registry
        sa.Column("input_price_per_m", sa.Float, nullable=True),
        sa.Column("output_price_per_m", sa.Float, nullable=True),
        sa.Column("char_price_per_m", sa.Float, nullable=True),
        sa.Column("context_window", sa.Integer, nullable=True),
        sa.Column("max_output_tokens", sa.Integer, nullable=True),
        # Audit
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("created_by", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        # Timestamps
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index(
        "idx_pricing_overrides_active",
        "pricing_overrides",
        ["provider", "model_name"],
        postgresql_where=sa.text("is_active = true"),
    )

    # ── pricing_sync_log ────────────────────────────────────────────────────
    op.create_table(
        "pricing_sync_log",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        # "litellm_sync" | "openrouter_validation"
        sa.Column("sync_type", sa.String(50), nullable=False),
        # "running" | "success" | "partial" | "failed"
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),
        sa.Column("models_added", sa.Integer, nullable=False, server_default="0"),
        sa.Column("models_updated", sa.Integer, nullable=False, server_default="0"),
        sa.Column("models_unchanged", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("source_etag", sa.String(255), nullable=True),
        # Timing
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "idx_sync_log_type_started",
        "pricing_sync_log",
        ["sync_type", "started_at"],
    )


def downgrade() -> None:
    op.drop_index("idx_sync_log_type_started", table_name="pricing_sync_log")
    op.drop_table("pricing_sync_log")

    op.drop_index("idx_pricing_overrides_active", table_name="pricing_overrides")
    op.drop_table("pricing_overrides")

    op.drop_index("idx_pricing_registry_provider_model", table_name="model_pricing_registry")
    op.drop_index("idx_mpr_model_name", table_name="model_pricing_registry")
    op.drop_index("idx_mpr_provider", table_name="model_pricing_registry")
    op.drop_index("idx_mpr_litellm_key", table_name="model_pricing_registry")
    op.drop_table("model_pricing_registry")
