"""Usage Explorer request/response schemas (Gap #1)."""


from pydantic import BaseModel, Field


class UsageByModelTrendPoint(BaseModel):
    """Single point in model usage trend."""

    date: str
    provider: str
    model: str
    cost_cents: int
    request_count: int
    total_tokens: int


class UsageByModelSummary(BaseModel):
    """Model usage summary."""

    provider: str
    model: str
    cost_cents: int
    request_count: int
    total_tokens: int


class UsageByModelResponse(BaseModel):
    """Usage by model response."""

    trend: list[UsageByModelTrendPoint]
    summary: list[UsageByModelSummary]


class FeatureBreakdown(BaseModel):
    """Feature usage breakdown."""

    feature: str
    cost_cents: int
    request_count: int
    total_tokens: int


class UsageByFeatureResponse(BaseModel):
    """Usage by feature response."""

    breakdown: list[FeatureBreakdown]


class UserBreakdown(BaseModel):
    """Per-user cost breakdown."""

    end_user_id: str
    cost_cents: int
    request_count: int
    total_tokens: int


class UsageByUserResponse(BaseModel):
    """Usage by user response."""

    users: list[UserBreakdown]


class DailyUsage(BaseModel):
    """Daily usage data with spike indicator."""

    date: str
    cost_cents: int
    request_count: int
    is_spike: bool = False


class UsageByDayResponse(BaseModel):
    """Usage by day response."""

    daily_usage: list[DailyUsage]


class HourlyUsage(BaseModel):
    """Hourly usage data."""

    hour: int
    request_count: int
    cost_cents: int
    avg_latency: float


class UsageByHourResponse(BaseModel):
    """Usage by hour response with insights (Gap #13)."""

    hourly_usage: list[HourlyUsage]
    insights: list[str]  # Gap #13: Usage insights


class EnvironmentBreakdown(BaseModel):
    """Environment usage breakdown."""

    environment: str
    cost_cents: int
    request_count: int
    total_tokens: int


class UsageByEnvironmentResponse(BaseModel):
    """Usage by environment response."""

    breakdown: list[EnvironmentBreakdown]


class ProviderBreakdown(BaseModel):
    """Provider usage breakdown."""

    provider: str
    cost_cents: int
    request_count: int
    total_tokens: int


class UsageByProviderResponse(BaseModel):
    """Usage by provider response."""

    breakdown: list[ProviderBreakdown]


class UsageExportParams(BaseModel):
    """Usage export parameters."""

    format: str = Field(default="csv", pattern="^(csv)$")
    view: str = Field(
        default="by-model",
        pattern="^(by-model|by-feature|by-user|by-day|by-hour)$",
    )
