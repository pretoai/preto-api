"""Agent run tracking schemas (Phase 2 ICP)."""

from datetime import datetime

from pydantic import BaseModel, Field


class AgentRunSummary(BaseModel):
    """Summary of a single agent run."""

    agent_run_id: str
    workspace_id: int
    started_at: datetime
    ended_at: datetime
    request_count: int
    total_cost_cents: int
    total_prompt_tokens: int
    total_completion_tokens: int
    models_used: list[str]
    providers_used: list[str]
    feature_tag: str | None = None
    duration_ms: int | None = None


class AgentRunListResponse(BaseModel):
    """Paginated list of agent runs."""

    runs: list[AgentRunSummary]
    total: int
    page: int = 1
    page_size: int = 20


class AgentRunDetailResponse(BaseModel):
    """Detailed agent run with individual requests."""

    summary: AgentRunSummary
    requests: list[dict]  # Individual llm_request rows


class AgentRunStatsResponse(BaseModel):
    """Aggregate statistics for agent runs."""

    total_runs: int
    avg_cost_cents: float
    median_cost_cents: float
    p95_cost_cents: float
    avg_requests_per_run: float
    total_cost_cents: int
