"""Alert schemas."""

from datetime import datetime

from pydantic import BaseModel, Field


class AlertRuleCreate(BaseModel):
    """Request to create alert rule."""

    name: str = Field(..., min_length=1, max_length=255, description="Alert rule name")
    type: str = Field(..., description="Alert type (budget_threshold, model_budget, cost_spike, daily_summary, error_rate)")
    description: str | None = Field(None, max_length=1000, description="Optional description")
    threshold_config: dict = Field(..., description="Threshold configuration (varies by type)")
    channels: list[str] = Field(..., min_items=1, description="Notification channels (email, slack, webhook)")
    email_recipients: list[str] | None = Field(None, description="Email recipients (if email channel enabled)")
    slack_webhook_url: str | None = Field(None, max_length=512, description="Slack webhook URL (if slack channel enabled)")
    webhook_url: str | None = Field(None, max_length=512, description="Webhook URL (if webhook channel enabled)")
    is_active: bool = Field(True, description="Whether rule is active")
    cooldown_minutes: int = Field(60, ge=0, le=1440, description="Cooldown period (0-1440 minutes)")


class AlertRuleUpdate(BaseModel):
    """Request to update alert rule."""

    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = Field(None, max_length=1000)
    threshold_config: dict | None = None
    channels: list[str] | None = Field(None, min_items=1)
    email_recipients: list[str] | None = None
    slack_webhook_url: str | None = Field(None, max_length=512)
    webhook_url: str | None = Field(None, max_length=512)
    is_active: bool | None = None
    cooldown_minutes: int | None = Field(None, ge=0, le=1440)


class AlertRuleResponse(BaseModel):
    """Alert rule response."""

    id: int
    name: str
    type: str
    description: str | None
    threshold_config: dict
    channels: list[str]
    is_active: bool
    cooldown_minutes: int
    created_at: str


class AlertRuleDetailResponse(AlertRuleResponse):
    """Detailed alert rule response."""

    email_recipients: list[str] | None
    slack_webhook_url: str | None
    webhook_url: str | None


class AlertEventResponse(BaseModel):
    """Alert event response."""

    id: int
    type: str
    severity: str
    title: str
    message: str
    event_data: dict
    channels_notified: list[str]
    acknowledged: bool
    created_at: str


class AlertEventDetailResponse(AlertEventResponse):
    """Detailed alert event response."""

    acknowledged_at: str | None
    acknowledged_by_user_id: int | None
    alert_rule_id: int | None


class AlertEventListResponse(BaseModel):
    """List of alert events with pagination."""

    events: list[AlertEventResponse]
    total: int
    limit: int
    offset: int
