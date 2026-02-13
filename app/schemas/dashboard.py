"""Dashboard request/response schemas."""

from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class DashboardKPIs(BaseModel):
    """Dashboard KPI metrics."""

    total_cost_cents: int
    total_requests: int
    total_tokens: int
    avg_latency_ms: float
    cost_change_percent: float
    requests_change_percent: float


class CostTrendPoint(BaseModel):
    """Single point in cost trend."""

    date: str
    cost_cents: int
    request_count: int


class ModelCostBreakdown(BaseModel):
    """Cost breakdown by model."""

    provider: str
    model: str
    cost_cents: int
    request_count: int
    total_tokens: int


class RecentActivity(BaseModel):
    """Recent request activity."""

    request_id: str
    timestamp: str
    provider: str
    model: str
    feature: str
    cost_cents: int
    total_tokens: int
    status: int


class DashboardResponse(BaseModel):
    """Complete dashboard response."""

    kpis: DashboardKPIs
    cost_trend: list[CostTrendPoint]
    cost_by_model: list[ModelCostBreakdown]
    recent_activity: list[RecentActivity]
