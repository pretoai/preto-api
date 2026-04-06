"""Pydantic schemas for the dynamic pricing registry API."""

from datetime import datetime

from pydantic import BaseModel, field_validator, model_validator


class PricingRegistryEntryOut(BaseModel):
    """A single model entry returned by the internal pricing registry endpoint."""

    provider: str
    model_name: str

    # USD per 1M tokens
    input_price_per_m: float
    output_price_per_m: float
    char_price_per_m: float | None = None

    context_window: int | None = None
    max_output_tokens: int | None = None

    supports_function_calling: bool = False
    supports_vision: bool = False
    supports_streaming: bool = True
    supports_response_schema: bool = False
    supports_reasoning: bool = False
    supports_prompt_caching: bool = False

    # Gap 3.2: Context-length tiered pricing (Gemini models).
    # Non-null when the model has a long-context threshold (e.g. Gemini 2.5 Pro/Flash).
    long_context_input_cost_per_m: float | None = None
    long_context_output_cost_per_m: float | None = None
    long_context_threshold_tokens: int | None = None

    # Whether this entry has an active override applied
    overridden: bool = False

    updated_at: datetime

    model_config = {"from_attributes": True}


class ProviderDefault(BaseModel):
    """Provider-level fallback pricing used when a specific model is not in the registry."""

    # USD per 1M tokens
    input_price_per_m: float
    output_price_per_m: float


# Hardcoded provider defaults (USD per 1M tokens).
# Used as the Step 3 fallback in preto-proxy when an exact/normalized model match fails.
# Source: spec Appendix A, values converted from per-token (×1_000_000).
PROVIDER_DEFAULTS: dict[str, ProviderDefault] = {
    "openai":    ProviderDefault(input_price_per_m=10.0,  output_price_per_m=30.0),
    "anthropic": ProviderDefault(input_price_per_m=3.0,   output_price_per_m=15.0),
    "google":    ProviderDefault(input_price_per_m=0.5,   output_price_per_m=1.5),
    "bedrock":   ProviderDefault(input_price_per_m=8.0,   output_price_per_m=24.0),
    "azure":     ProviderDefault(input_price_per_m=10.0,  output_price_per_m=30.0),
    "groq":      ProviderDefault(input_price_per_m=0.5,   output_price_per_m=1.5),
    "together":  ProviderDefault(input_price_per_m=1.0,   output_price_per_m=3.0),
    "fireworks": ProviderDefault(input_price_per_m=1.0,   output_price_per_m=3.0),
    "deepseek":  ProviderDefault(input_price_per_m=0.5,   output_price_per_m=2.0),
    "mistral":   ProviderDefault(input_price_per_m=2.0,   output_price_per_m=6.0),
    "nvidia":    ProviderDefault(input_price_per_m=1.0,   output_price_per_m=2.0),
    "cohere":    ProviderDefault(input_price_per_m=1.0,   output_price_per_m=2.0),
}

GLOBAL_DEFAULT = ProviderDefault(input_price_per_m=10.0, output_price_per_m=30.0)


class PricingRegistryResponse(BaseModel):
    """Full registry response served to preto-proxy via GET /internal/pricing-registry."""

    entries: list[PricingRegistryEntryOut]
    etag: str
    generated_at: datetime
    total_count: int

    # Provider-level fallback pricing (Step 3 in proxy fallback chain).
    # Keyed by normalized provider name (openai, anthropic, google, ...).
    provider_defaults: dict[str, ProviderDefault] = {}

    # Global fallback pricing (Step 4 — last resort when provider is also unknown).
    global_default: ProviderDefault = GLOBAL_DEFAULT


class PricingOverrideCreate(BaseModel):
    """Request body for creating a pricing override."""

    provider: str
    model_name: str

    # At least one pricing field must be provided
    input_price_per_m: float | None = None
    output_price_per_m: float | None = None
    char_price_per_m: float | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None

    notes: str | None = None
    created_by: str | None = None

    @model_validator(mode="after")
    def at_least_one_pricing_field(self) -> "PricingOverrideCreate":
        pricing_fields = [
            self.input_price_per_m,
            self.output_price_per_m,
            self.char_price_per_m,
            self.context_window,
            self.max_output_tokens,
        ]
        if all(f is None for f in pricing_fields):
            raise ValueError("At least one pricing or context field must be provided.")
        return self

    @field_validator("input_price_per_m", "output_price_per_m", "char_price_per_m", mode="before")
    @classmethod
    def non_negative_price(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("Price fields must be >= 0.")
        return v


class PricingOverrideOut(BaseModel):
    """Pricing override as returned by the admin API."""

    id: int
    provider: str
    model_name: str
    input_price_per_m: float | None = None
    output_price_per_m: float | None = None
    char_price_per_m: float | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    notes: str | None = None
    created_by: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PricingSyncLogOut(BaseModel):
    """Pricing sync log entry as returned by the admin API."""

    id: int
    sync_type: str
    status: str
    models_added: int
    models_updated: int
    models_unchanged: int
    error_message: str | None = None
    source_etag: str | None = None
    started_at: datetime
    finished_at: datetime | None = None

    model_config = {"from_attributes": True}


class PricingRegistryStats(BaseModel):
    """Summary stats for the pricing system health check."""

    total_models: int
    active_overrides: int
    last_sync: PricingSyncLogOut | None = None
    last_validation: PricingSyncLogOut | None = None
