"""Pydantic schemas for developer intelligence endpoints (/api/v1/dev/*)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Developer profile
# ---------------------------------------------------------------------------

class ToolConfig(BaseModel):
    tool_name: str
    plan_type: str = ""
    billing_mode: str = ""


class DeveloperProfileResponse(BaseModel):
    id: int
    user_id: int
    workspace_id: int
    tools_enabled: list[str]
    plan_types: dict[str, str]
    billing_modes: dict[str, str]
    privacy_send_prompts: bool
    privacy_send_file_paths: bool
    privacy_send_commands: bool
    digest_enabled: bool
    digest_day_of_week: int
    last_daemon_heartbeat_at: datetime | None
    daemon_version: str | None
    onboarding_mode: str
    onboarding_completed: bool
    created_at: datetime
    updated_at: datetime


class DeveloperProfileUpdate(BaseModel):
    tools_enabled: list[str] | None = None
    plan_types: dict[str, str] | None = None
    billing_modes: dict[str, str] | None = None
    privacy_send_prompts: bool | None = None
    privacy_send_file_paths: bool | None = None
    privacy_send_commands: bool | None = None
    digest_enabled: bool | None = None
    digest_day_of_week: int | None = None
    onboarding_mode: str | None = None
    onboarding_completed: bool | None = None


class ToolConfigRequest(BaseModel):
    tool_name: str
    plan_type: str = ""
    billing_mode: str = ""
    enabled: bool = True


# ---------------------------------------------------------------------------
# Developer overview KPIs
# ---------------------------------------------------------------------------

class DevToolKPI(BaseModel):
    tool_name: str
    sessions: int
    cost_usd: float
    tokens: int


class CreditProjection(BaseModel):
    """Estimated credit/quota exhaustion projection for subscription users."""

    current_usage_rate_per_day: int = 0         # tokens/day (rolling average)
    estimated_reset_date: datetime | None = None
    will_exhaust_before_reset: bool = False
    estimated_credits_used_pct: float = 0.0     # 0-100
    recommended_action: str | None = None


class DevOverviewResponse(BaseModel):
    # This week
    total_sessions_week: int
    total_cost_usd_week: float
    total_tokens_week: int
    active_tools: list[str]

    # Active recommendations
    active_recommendation_count: int
    top_recommendation_title: str | None = None
    top_recommendation_rule_code: str | None = None

    # Quota estimate (for subscription users)
    quota_used_pct: float | None = None
    quota_reset_date: date | None = None

    # Credit exhaustion projection (subscription users only)
    credit_projection: CreditProjection | None = None

    # Tool breakdown for this week
    tool_breakdown: list[DevToolKPI]

    # Spark chart data: daily cost for last 7 days
    daily_cost_usd: list[dict[str, Any]] = Field(
        default_factory=list,
        description="[{date: 'YYYY-MM-DD', cost_usd: 1.23}, ...]",
    )


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

class DevSessionListItem(BaseModel):
    session_id: str
    tool_name: str
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: int | None
    total_turns: int
    total_tokens: int
    total_cost_usd: float
    cache_read_tokens: int
    cache_write_tokens: int
    cache_hit_rate: float
    models_used: list[str]
    plan_type: str
    billing_mode: str
    peak_context_tokens: int
    # Developer intelligence fields
    git_branch: str = ""
    project: str = ""                   # display name from developer_projects
    efficiency_score: int = 0           # 0-100 composite metric
    top_issues: list[str] = Field(default_factory=list)  # e.g. ["context_bloat"]


class DevTurnDetail(BaseModel):
    turn_number: int
    timestamp: datetime
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    context_tokens_at_turn: int
    files_read: list[str]
    files_written: list[str]
    commands_run: list[str]
    is_compaction: bool
    cost_usd: float


class DevSessionDetail(BaseModel):
    session_id: str
    tool_name: str
    started_at: datetime
    ended_at: datetime | None
    total_turns: int
    total_cost_usd: float
    total_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cache_hit_rate: float
    peak_context_tokens: int
    models_used: list[str]
    all_files_read: list[str]
    all_files_written: list[str]
    plan_type: str
    billing_mode: str
    turns: list[DevTurnDetail]


# ---------------------------------------------------------------------------
# Tool breakdown
# ---------------------------------------------------------------------------

class DevToolBreakdown(BaseModel):
    tool_name: str
    plan_type: str
    billing_mode: str
    sessions_week: int
    sessions_month: int
    tokens_week: int
    tokens_month: int
    cost_usd_week: float
    cost_usd_month: float
    cache_hit_rate: float
    last_seen_at: datetime | None
    is_connected: bool


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

class DevRecommendationResponse(BaseModel):
    id: int
    rule_code: str
    rule_category: str
    tool_name: str
    session_id: str | None
    title: str
    description: str
    severity: str
    estimated_savings_cents_monthly: int
    estimated_savings_label: str | None
    evidence: dict[str, Any]
    status: str
    period_start: datetime
    period_end: datetime
    created_at: datetime


class DismissRecommendationRequest(BaseModel):
    reason: str | None = None


# ---------------------------------------------------------------------------
# Weekly digest
# ---------------------------------------------------------------------------

class DevDigestResponse(BaseModel):
    id: int
    workspace_id: int
    user_id: int
    week_start: date
    week_end: date
    total_sessions: int
    total_turns: int
    total_tokens: int
    total_cost_usd: Decimal
    tool_breakdown: dict[str, Any]
    model_breakdown: dict[str, Any]
    top_recommendations: list[Any]
    quota_status: dict[str, Any]
    wow_change_pct: Decimal | None
    digest_data: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------------------
# Quota estimate
# ---------------------------------------------------------------------------

class DevQuotaToolStatus(BaseModel):
    tool_name: str
    plan_type: str
    billing_mode: str
    estimated_monthly_budget_usd: float | None
    spent_this_month_usd: float
    remaining_usd: float | None
    utilization_pct: float | None
    days_until_reset: int | None
    projected_overage_usd: float | None
    on_track: bool


class DevQuotaResponse(BaseModel):
    tools: list[DevQuotaToolStatus]
    billing_period_start: date
    billing_period_end: date
    total_spent_usd: float
    total_budget_usd: float | None


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

class DevProjectResponse(BaseModel):
    project_hash: str
    display_name: str
    tool_name: str
    session_count: int
    total_tokens: int
    last_seen_at: datetime
