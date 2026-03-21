"""API key schemas."""

from pydantic import BaseModel, Field

# Preto API Keys (Gap #11)


class PretoKeyCreate(BaseModel):
    """Request to create Preto API key."""

    name: str = Field(..., min_length=1, max_length=255, description="Key name")
    description: str | None = Field(None, max_length=1000, description="Optional description")
    monthly_budget_usd: float | None = Field(None, ge=0, description="Monthly budget in USD")
    tpm_limit: int | None = Field(None, ge=0, description="Tokens per minute limit")
    rpm_limit: int | None = Field(None, ge=0, description="Requests per minute limit")
    allowed_models: list[str] | None = Field(None, description="List of allowed model names")


class PretoKeyUpdate(BaseModel):
    """Request to update Preto API key settings."""

    name: str | None = Field(None, min_length=1, max_length=255, description="Key name")
    description: str | None = Field(None, max_length=1000, description="Optional description")
    monthly_budget_usd: float | None = Field(None, ge=0, description="Monthly budget in USD")
    tpm_limit: int | None = Field(None, ge=0, description="Tokens per minute limit")
    rpm_limit: int | None = Field(None, ge=0, description="Requests per minute limit")
    allowed_models: list[str] | None = Field(None, description="List of allowed model names")


class PretoKeyResponse(BaseModel):
    """Preto API key response (without full key)."""

    id: int
    name: str
    description: str | None
    key_prefix: str
    hint: str
    is_active: bool
    created_at: str
    last_used_at: str | None
    monthly_budget_usd: float | None = None
    tpm_limit: int | None = None
    rpm_limit: int | None = None
    allowed_models: list[str] | None = None


class PretoKeyCreateResponse(BaseModel):
    """Response after creating Preto API key (includes full key - shown once)."""

    id: int
    name: str
    api_key: str  # Full key - only shown once!
    hint: str
    message: str = "Save this API key securely. It will not be shown again."


# Provider Keys (with AES-256 encryption)


class ProviderKeyCreate(BaseModel):
    """Request to create provider API key."""

    provider: str = Field(..., description="Provider name (openai, anthropic, cohere, etc.)")
    name: str = Field(..., min_length=1, max_length=255, description="User-friendly name")
    api_key: str = Field(..., min_length=1, description="Provider API key (will be encrypted)")


class ProviderKeyUpdate(BaseModel):
    """Request to update provider API key."""

    name: str | None = Field(None, min_length=1, max_length=255)
    api_key: str | None = Field(None, min_length=1, description="New API key (will be encrypted)")


class ProviderKeyResponse(BaseModel):
    """Provider key response (without decrypted key)."""

    id: int
    provider: str
    name: str
    hint: str  # Last 4 chars
    is_active: bool
    created_at: str


class ProviderKeyWithDecryptedResponse(ProviderKeyResponse):
    """Provider key response with decrypted key (use carefully!)."""

    api_key: str  # Decrypted key
