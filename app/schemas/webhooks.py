"""Webhook schemas."""

from pydantic import BaseModel, Field


class WebhookCreate(BaseModel):
    """Request to create a webhook."""

    name: str = Field(..., min_length=1, max_length=255, description="Webhook name")
    url: str = Field(..., min_length=1, max_length=1024, description="Webhook delivery URL")
    secret: str = Field(..., min_length=1, max_length=512, description="HMAC signing secret")
    events: list[str] = Field(
        ...,
        min_length=1,
        description="Event types to subscribe to (e.g. budget_alert, spend_spike, daily_summary)",
    )
    is_active: bool = Field(True, description="Whether webhook is active")


class WebhookUpdate(BaseModel):
    """Request to update a webhook."""

    name: str | None = Field(None, min_length=1, max_length=255)
    url: str | None = Field(None, min_length=1, max_length=1024)
    secret: str | None = Field(None, min_length=1, max_length=512)
    events: list[str] | None = Field(None, min_length=1)
    is_active: bool | None = None


class WebhookResponse(BaseModel):
    """Webhook response."""

    id: int
    name: str
    url: str
    events: list[str]
    is_active: bool
    created_at: str


class WebhookDetailResponse(WebhookResponse):
    """Detailed webhook response (includes secret hint)."""

    secret_hint: str
    updated_at: str


class WebhookTestResponse(BaseModel):
    """Response from test webhook delivery."""

    success: bool
    status_code: int | None = None
    error: str | None = None
    attempts: int
