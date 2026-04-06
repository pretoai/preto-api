"""Dynamic pricing registry models for LLM cost tracking."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ModelPricingRegistry(Base, TimestampMixin):
    """
    Auto-synced pricing registry populated from LiteLLM GitHub JSON (~2,600 models).
    Prices stored as USD per 1M tokens (same convention as preto-proxy internals).
    Source values from LiteLLM are per-token; converted at ingest via × 1_000_000.
    """

    __tablename__ = "model_pricing_registry"
    __table_args__ = (
        Index("idx_pricing_registry_provider_model", "provider", "model_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # LiteLLM-style key used as the stable deduplication key (e.g. "gpt-4o", "anthropic/claude-sonnet-4-5")
    litellm_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True, index=True)

    # Normalized provider (openai, anthropic, google, nvidia, bedrock, azure, ...)
    provider: Mapped[str] = mapped_column(String(100), nullable=False, index=True)

    # Model identifier within the provider
    model_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)

    # Standard pricing — USD per 1M tokens
    input_price_per_m: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    output_price_per_m: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Character-based pricing for TTS models (USD per 1M chars); null for token-based models
    char_price_per_m: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Context window dimensions
    context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Capabilities used by the routing engine for constraint checking
    supports_function_calling: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supports_vision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supports_streaming: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    supports_response_schema: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supports_reasoning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supports_prompt_caching: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Gap 3.2: Context-length tiered pricing (Gemini 2.5 Pro/Flash and future models).
    # When long_context_threshold_tokens > 0 and input_tokens > threshold,
    # the long_context_*_per_m rates apply instead of standard rates.
    long_context_input_cost_per_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    long_context_output_cost_per_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    long_context_threshold_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Source metadata
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    litellm_raw: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    def __repr__(self) -> str:
        return f"<ModelPricingRegistry(litellm_key={self.litellm_key}, provider={self.provider})>"


class PricingOverride(Base, TimestampMixin):
    """
    Manual pricing corrections that always supersede the auto-synced registry.
    Only non-NULL fields override the registry value; NULL means "inherit from registry".
    """

    __tablename__ = "pricing_overrides"
    __table_args__ = (
        Index(
            "idx_pricing_overrides_active",
            "provider",
            "model_name",
            postgresql_where="is_active = true",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)

    # Override fields — only non-NULL values replace the registry
    input_price_per_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    output_price_per_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    char_price_per_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Audit fields
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    def __repr__(self) -> str:
        return f"<PricingOverride(provider={self.provider}, model={self.model_name}, active={self.is_active})>"


class PricingSyncLog(Base):
    """Audit trail for every pricing sync operation (LiteLLM or OpenRouter validation)."""

    __tablename__ = "pricing_sync_log"
    __table_args__ = (
        Index("idx_sync_log_type_started", "sync_type", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # "litellm_sync" | "openrouter_validation"
    sync_type: Mapped[str] = mapped_column(String(50), nullable=False)

    # "running" | "success" | "partial" | "failed"
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")

    # Statistics
    models_added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    models_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    models_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Error details
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # HTTP ETag from upstream source (for conditional GET on next run)
    source_etag: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Timing
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def __repr__(self) -> str:
        return f"<PricingSyncLog(type={self.sync_type}, status={self.status})>"
