"""Log schemas."""

from datetime import datetime

from pydantic import BaseModel, Field


class RequestLogResponse(BaseModel):
    """Request log response."""

    request_id: str
    timestamp: str
    model: str
    feature: str | None
    end_user_id: str | None
    prompt: str  # "[Privacy: Disabled]" if logging disabled
    completion: str  # "[Privacy: Disabled]" if logging disabled
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    total_cost_cents: int
    status_code: int
    latency_ms: int
    metadata: str | None
    model_requested: str | None = None
    model_routed: str | None = None
    routing_applied: bool = False
    routing_reason: str | None = None
    routing_confidence: float | None = None
    thinking_tokens: int = 0
    has_trace_data: bool = False  # True when per-stage timestamps are present (proxy ≥ v009 migration)


class RequestLogDetailResponse(RequestLogResponse):
    """Detailed request log response."""

    provider: str | None
    provider_request_id: str | None


class RequestLogListRequest(BaseModel):
    """Request log list filters."""

    start_date: datetime = Field(..., description="Start date (ISO 8601)")
    end_date: datetime = Field(..., description="End date (ISO 8601)")
    limit: int = Field(100, ge=1, le=1000, description="Max results (1-1000)")
    offset: int = Field(0, ge=0, description="Pagination offset")
    model: str | None = Field(None, description="Filter by model")
    feature: str | None = Field(None, description="Filter by feature")
    end_user_id: str | None = Field(None, description="Filter by end user")
    search: str | None = Field(None, max_length=255, description="Search in metadata")
    min_cost_cents: int | None = Field(None, ge=0, description="Min cost filter")
    max_cost_cents: int | None = Field(None, ge=0, description="Max cost filter")
    status_code: int | None = Field(None, ge=100, le=599, description="Filter by status code")


class RequestLogListResponse(BaseModel):
    """List of request logs with pagination."""

    logs: list[RequestLogResponse]
    total: int
    limit: int
    offset: int


class RequestLogExportRequest(BaseModel):
    """Request log export request."""

    start_date: datetime = Field(..., description="Start date (ISO 8601)")
    end_date: datetime = Field(..., description="End date (ISO 8601)")
    format: str = Field("csv", description="Export format (csv or json)")
