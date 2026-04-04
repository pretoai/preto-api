"""Pydantic schemas for routing configuration API."""

from pydantic import BaseModel, Field


class RoutingConfigResponse(BaseModel):
    enabled: bool
    dry_run: bool
    dry_run_override: bool
    confidence_threshold: float
    mode: str
    paused_reason: str | None
    simulation_ready: bool  # dry_run_override=True AND >14 days elapsed


class UpdateRoutingConfigRequest(BaseModel):
    enabled: bool | None = None
    dry_run: bool | None = None
    confidence_threshold: float | None = Field(None, ge=0.0, le=1.0)
    mode: str | None = None


class RoutingRuleCreate(BaseModel):
    name: str
    priority: int = 100
    max_tokens: int | None = None
    min_tokens: int | None = None
    target_model: str
    target_provider: str
    description: str | None = None


class RoutingRuleResponse(BaseModel):
    id: int
    name: str
    priority: int
    max_tokens: int | None
    min_tokens: int | None
    target_model: str
    target_provider: str
    is_active: bool
    is_builtin: bool
    description: str | None

    class Config:
        from_attributes = True


class RoutingModelOption(BaseModel):
    value: str
    label: str
