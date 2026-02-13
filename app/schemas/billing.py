"""Billing schemas."""

from pydantic import BaseModel


class BillingInfoResponse(BaseModel):
    """Billing information response."""

    workspace_id: int
    current_plan: str
    stripe_customer_id: str | None
    stripe_subscription_id: str | None
    plan_limits: dict
    billing_portal_url: str | None


class StripeWebhookResponse(BaseModel):
    """Stripe webhook processing response."""

    status: str
    event_type: str | None = None
    event_id: str
    action: str | None = None
    workspace_id: int | None = None
    plan: str | None = None
    reason: str | None = None
