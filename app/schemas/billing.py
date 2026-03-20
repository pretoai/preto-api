"""Billing schemas."""

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class CheckoutRequest(BaseModel):
    """Request to create a checkout session."""

    plan: str  # "pro" | "business" | "scale"


class ContactRequest(BaseModel):
    """Request from a non-India user to get pricing info."""

    name: str
    email: str
    company: str
    plan: str  # "pro" | "business" | "scale"
    message: str = ""


class DowngradeRequest(BaseModel):
    """Request to schedule a plan downgrade."""

    plan: str  # target plan tier


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class CheckoutResponse(BaseModel):
    """Response from creating a checkout session."""

    checkout_url: str
    session_id: str
    provider: str


class DowngradeResponse(BaseModel):
    """Response from scheduling a downgrade."""

    status: str
    message: str
    plan: str
    effective_date: str | None = None


class WebhookResponse(BaseModel):
    """Generic webhook processing response."""

    status: str
    event_type: str | None = None
    event_id: str
    action: str | None = None
    workspace_id: int | None = None
    plan: str | None = None
    reason: str | None = None


class SubscriptionInfo(BaseModel):
    """Subscription details embedded in billing info."""

    subscription_id: str
    provider: str
    status: str
    current_period_end: str | None = None
    cancel_at_period_end: bool = False


class BillingInfoResponse(BaseModel):
    """Full billing information response."""

    workspace_id: int
    current_plan: str
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    razorpay_customer_id: str | None = None
    plan_limits: dict
    billing_portal_url: str | None = None
    subscription: dict | None = None
    seats_used: int | None = None
    seats_limit: int | None = None


# Backward compat alias used by the legacy /billing/info + /billing/webhook endpoints
StripeWebhookResponse = WebhookResponse
