"""Recommendation request/response schemas."""

from typing import Any

from pydantic import BaseModel, Field


class RecommendationResponse(BaseModel):
    """Recommendation response."""

    id: int
    type: str
    title: str
    description: str
    estimated_savings_cents_monthly: int
    estimated_savings_percentage: float
    evidence: dict[str, Any]
    implementation_guide: str
    implementation_difficulty: str
    status: str
    implemented_at: str | None
    actual_savings_cents_monthly: int | None
    remind_at: str | None = None
    dismissal_reason: str | None = None
    created_at: str
    expires_at: str | None


class GenerateRecommendationsRequest(BaseModel):
    """Request to generate recommendations."""

    lookback_days: int = Field(default=30, ge=7, le=90, description="Days to analyze (7-90)")


class GenerateRecommendationsResponse(BaseModel):
    """Response from generating recommendations."""

    recommendations_created: int
    recommendation_ids: list[int]


class ImplementRecommendationResponse(BaseModel):
    """Response from implementing recommendation."""

    id: int
    status: str
    implemented_at: str


class DismissRecommendationRequest(BaseModel):
    """Request to dismiss recommendation."""

    reason: str | None = Field(None, max_length=500)


class DismissRecommendationResponse(BaseModel):
    """Response from dismissing recommendation."""

    id: int
    status: str
    dismissed_at: str


class SnoozeRecommendationRequest(BaseModel):
    """Request to snooze recommendation."""

    remind_at: str = Field(..., description="ISO datetime string for when to resurface the recommendation")


class SnoozeRecommendationResponse(BaseModel):
    """Response from snoozing recommendation."""

    id: int
    status: str
    remind_at: str


class UpdateSavingsRequest(BaseModel):
    """Request to update actual savings."""

    actual_savings_cents_monthly: int = Field(..., ge=0)


class UpdateSavingsResponse(BaseModel):
    """Response from updating savings."""

    id: int
    estimated_savings_cents_monthly: int
    actual_savings_cents_monthly: int
    savings_accuracy_percent: float


class RecommendationSummary(BaseModel):
    """Summary of recommendations for workspace."""

    total_recommendations: int
    active_recommendations: int
    implemented_recommendations: int
    dismissed_recommendations: int
    total_estimated_savings_cents_monthly: int
    total_actual_savings_cents_monthly: int


# Phase B analytics schemas


class TrendPoint(BaseModel):
    """A single point in a recommendation trend time series."""

    date: str
    value: float


class TrendResponse(BaseModel):
    """30-day daily metric trend for a recommendation."""

    points: list[TrendPoint]
    metric_label: str


class BreakdownRow(BaseModel):
    """A single row in a recommendation impact breakdown."""

    label: str
    request_count: int
    cost_cents: int
    pct: float


class BreakdownResponse(BaseModel):
    """Affected request breakdown by dimension."""

    by_feature: list[BreakdownRow]
    by_model: list[BreakdownRow]
    by_user: list[BreakdownRow]
    by_api_key: list[BreakdownRow]


class TrackingPoint(BaseModel):
    """A single data point in the post-implementation tracking chart."""

    date: str
    value: float
    period: str  # "before" | "after"


class TrackingResponse(BaseModel):
    """Before/after cost comparison for implemented recommendation."""

    points: list[TrackingPoint]
    implemented_at: str
    avg_before: float
    avg_after: float
    metric_label: str
