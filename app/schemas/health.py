"""Health check schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ServiceStatus(BaseModel):
    """Individual service status."""

    status: str
    latency_ms: float | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    timestamp: datetime
    services: dict[str, ServiceStatus]
