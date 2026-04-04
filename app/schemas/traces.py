"""Request trace schemas — full pipeline visibility per request."""

from typing import Any

from pydantic import BaseModel


class TraceStageDetails(BaseModel):
    """Stage-specific details (open-ended dict to accommodate per-stage variation)."""

    model_config = {"extra": "allow"}


class TraceStage(BaseModel):
    """A single pipeline stage in the request trace."""

    name: str
    display_name: str
    status: str  # "completed" | "skipped" | "error"
    started_at_ms: float
    completed_at_ms: float
    duration_ms: float
    details: dict[str, Any]


class TracePipeline(BaseModel):
    """The pipeline containing all stages."""

    stages: list[TraceStage]


class TraceSummary(BaseModel):
    """High-level KPIs for the trace summary bar."""

    provider: str | None
    model: str | None
    status: str  # "success" | "error"
    cost_usd: float
    input_tokens: int
    output_tokens: int
    pii_detected: bool
    pii_entities_count: int
    pii_entities_masked: int
    feature_tag: str | None
    document_type: str | None
    environment: str | None


class TraceLatencyBreakdown(BaseModel):
    """Latency breakdown across pipeline stages."""

    auth_ms: float
    pii_masking_ms: float
    provider_ms: float
    response_forwarding_ms: float
    total_ms: float
    preto_overhead_ms: float
    preto_overhead_pct: float


class TraceResponse(BaseModel):
    """Full request trace response."""

    request_id: str
    timestamp: str
    total_latency_ms: float
    pipeline: TracePipeline
    summary: TraceSummary
    latency_breakdown: TraceLatencyBreakdown
