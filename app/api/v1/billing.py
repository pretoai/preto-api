"""Billing endpoints with Razorpay integration."""

from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.config import settings
from app.schemas.billing import (
    BillingInfoResponse,
    CheckoutRequest,
    CheckoutResponse,
    ContactRequest,
    DowngradeRequest,
    DowngradeResponse,
    StripeWebhookResponse,
    WebhookResponse,
)
from app.services.billing_service import BillingService

router = APIRouter(prefix="/billing", tags=["billing"])


# ---------------------------------------------------------------------------
# GET /billing/plans — plan pricing (public, no auth required)
# ---------------------------------------------------------------------------


@router.get(
    "/plans",
    summary="Get available plans and pricing",
    description="Returns plan tiers with pricing and limits. Pass ?country=IN to get INR pricing with Razorpay checkout enabled.",
)
async def get_plans(country: str = "") -> dict:
    """Return plan configurations. Country determines currency and checkout availability."""
    from app.core.plans import PLAN_CONFIGS

    is_india = country.upper() == "IN"
    currency = "INR" if is_india else "USD"

    plans = []
    for tier, cfg in PLAN_CONFIGS.items():
        price = cfg.price_inr_monthly if is_india else cfg.price_usd_monthly
        plans.append({
            "tier": tier.value,
            "name": cfg.display_name,
            "price": price,
            "max_requests": cfg.max_requests,
            "max_members": cfg.max_members,
            "data_retention_days": cfg.data_retention_days,
            "support_level": cfg.support_level,
        })

    return {
        "currency": currency,
        "checkout_enabled": is_india,
        "plans": plans,
    }


# ---------------------------------------------------------------------------
# POST /billing/contact — pricing inquiry from non-India users
# ---------------------------------------------------------------------------


@router.post(
    "/contact",
    summary="Submit pricing inquiry",
    description="Submit a contact request for pricing. Sends an email to the sales team.",
)
async def submit_contact_request(request: ContactRequest) -> dict:
    """Send a pricing inquiry email to the internal team."""
    from app.services.email_service import EmailService

    email_service = EmailService()
    try:
        await email_service.send_contact_request_email(
            name=request.name,
            email=request.email,
            company=request.company,
            plan=request.plan,
            message=request.message,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send contact request: {e}",
        )

    return {"status": "sent", "message": "We'll reach out to you shortly."}


# ---------------------------------------------------------------------------
# GET /billing — primary billing info endpoint
# ---------------------------------------------------------------------------


@router.get(
    "",
    summary="Get billing information",
    description="Get current plan, usage, seats, and subscription details.",
)
@require_permission("workspace:read")
async def get_billing(
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Get billing information with usage stats."""
    from datetime import datetime

    from app.core.clickhouse import get_clickhouse_client
    from app.core.constants import PLAN_LIMITS, PlanTier
    from app.repositories.member_repo import MemberRepository
    from app.repositories.subscription_repo import SubscriptionRepository

    plan_tier = PlanTier(workspace.plan)
    plan_limits = PLAN_LIMITS.get(plan_tier, {})

    # Current month usage from ClickHouse
    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    ch_client = get_clickhouse_client()
    usage_query = """
    SELECT COUNT(*) as total_requests
    FROM llm_requests
    WHERE workspace_id = {workspace_id:UInt32}
      AND timestamp >= {month_start:DateTime}
      AND timestamp < {now:DateTime}
    """
    usage_result = ch_client.query(
        usage_query,
        parameters={
            "workspace_id": workspace.id,
            "month_start": month_start,
            "now": now,
        },
    )
    total_requests = usage_result.first_row[0] if usage_result.row_count > 0 else 0

    member_repo = MemberRepository(db)
    seats_used = await member_repo.count_workspace_members(workspace.id)

    sub_repo = SubscriptionRepository(db)
    subscription = await sub_repo.get_active_by_workspace(workspace.id)
    sub_info = None
    if subscription:
        sub_info = {
            "subscription_id": subscription.provider_subscription_id,
            "provider": subscription.provider,
            "status": subscription.status,
            "current_period_end": (
                subscription.current_period_end.isoformat()
                if subscription.current_period_end
                else None
            ),
            "cancel_at_period_end": subscription.cancel_at_period_end,
        }

    return {
        "plan": workspace.plan,
        "usage": total_requests,
        "limit": plan_limits.get("max_requests_per_month", 10000),
        "seats": seats_used,
        "seat_limit": plan_limits.get("max_team_members", 1),
        "subscription": sub_info,
        "razorpay_customer_id": workspace.razorpay_customer_id,
    }


# ---------------------------------------------------------------------------
# GET /billing/info — deprecated
# ---------------------------------------------------------------------------


@router.get(
    "/info",
    response_model=BillingInfoResponse,
    summary="Get billing information (deprecated)",
    description="Get current plan and billing details. Use GET /billing instead.",
    deprecated=True,
)
@require_permission("workspace:read")
async def get_billing_info(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> BillingInfoResponse:
    """Get billing information (deprecated — use GET /billing)."""
    service = BillingService(db)
    try:
        result = await service.get_billing_info(workspace.id)
        return BillingInfoResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# ---------------------------------------------------------------------------
# GET /billing/invoices
# ---------------------------------------------------------------------------


@router.get(
    "/invoices",
    summary="Get billing invoices",
    description="Get billing invoice history.",
)
@require_permission("billing:read")
async def get_invoices(
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict]:
    """Get billing invoices."""
    # TODO: Fetch from Razorpay invoices API
    return []


# ---------------------------------------------------------------------------
# POST /billing/checkout — Razorpay checkout
# ---------------------------------------------------------------------------


@router.post(
    "/checkout",
    response_model=CheckoutResponse,
    summary="Create Razorpay checkout session",
    description="Create a Razorpay subscription checkout for plan upgrade.",
)
@require_permission("billing:update")
async def create_checkout_session(
    request: CheckoutRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CheckoutResponse:
    """Create Razorpay checkout session."""
    from app.core.exceptions import BillingError, PaymentProviderError

    service = BillingService(db)
    try:
        result = await service.create_checkout(
            workspace_id=workspace.id,
            target_plan=request.plan,
            owner_email=current_member.user.email if hasattr(current_member, "user") and current_member.user else "",
            owner_name=current_member.user.full_name if hasattr(current_member, "user") and current_member.user and hasattr(current_member.user, "full_name") else "",
        )
        return CheckoutResponse(**result)
    except ValueError as e:
        raise BillingError(detail=str(e))
    except Exception as e:
        raise PaymentProviderError(detail=f"Payment provider error: {e}")


# ---------------------------------------------------------------------------
# POST /billing/downgrade
# ---------------------------------------------------------------------------


@router.post(
    "/downgrade",
    response_model=DowngradeResponse,
    summary="Schedule plan downgrade",
    description="Schedule a plan downgrade for end of billing period.",
)
@require_permission("billing:update")
async def downgrade_plan_endpoint(
    request: DowngradeRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DowngradeResponse:
    """Schedule plan downgrade."""
    from app.core.exceptions import BillingError

    service = BillingService(db)
    try:
        result = await service.schedule_downgrade(
            workspace_id=workspace.id,
            target_plan=request.plan,
        )
        return DowngradeResponse(**result)
    except ValueError as e:
        raise BillingError(detail=str(e))


# ---------------------------------------------------------------------------
# POST /billing/downgrade/cancel
# ---------------------------------------------------------------------------


@router.post(
    "/downgrade/cancel",
    summary="Cancel scheduled downgrade",
    description="Cancel a previously scheduled plan downgrade.",
)
@require_permission("billing:update")
async def cancel_scheduled_downgrade(
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Cancel a scheduled plan downgrade."""
    from app.core.exceptions import BillingError

    service = BillingService(db)
    try:
        return await service.cancel_scheduled_downgrade(workspace_id=workspace.id)
    except ValueError as e:
        raise BillingError(detail=str(e))


# ---------------------------------------------------------------------------
# GET /billing/portal
# ---------------------------------------------------------------------------


@router.get(
    "/portal",
    summary="Get billing portal URL",
    description="Get URL to billing portal for payment method management.",
)
@require_permission("billing:update")
async def get_customer_portal(
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Get billing portal URL."""
    # Razorpay does not have a self-serve customer portal like Stripe.
    # Return Stripe portal URL if stripe_customer_id is set; otherwise None.
    portal_url = None
    if workspace.stripe_customer_id:
        portal_url = f"https://billing.stripe.com/p/session/{workspace.stripe_customer_id}"
    return {"portal_url": portal_url}


# ---------------------------------------------------------------------------
# POST /billing/webhook/razorpay — Razorpay webhook (unauthenticated)
# ---------------------------------------------------------------------------


@router.post(
    "/webhook/razorpay",
    response_model=WebhookResponse,
    summary="Razorpay webhook endpoint",
    description="Handle Razorpay webhook events with HMAC signature validation.",
)
async def razorpay_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_razorpay_signature: str = Header("", alias="x-razorpay-signature"),
) -> WebhookResponse:
    """Handle Razorpay webhook with signature validation and idempotency.

    Processes:
    - subscription.activated
    - subscription.authenticated
    - subscription.charged
    - subscription.updated
    - subscription.cancelled
    - subscription.completed
    - subscription.halted
    - payment.captured
    - payment.failed
    """
    service = BillingService(db)
    raw_body = await request.body()

    try:
        result = await service.process_webhook(
            provider_name="razorpay",
            payload={},
            raw_body=raw_body,
            signature=x_razorpay_signature,
        )
        return WebhookResponse(
            status=result.get("status", "processed"),
            event_type=result.get("event_type"),
            event_id=result.get("event_id", ""),
            action=result.get("action"),
            workspace_id=result.get("workspace_id"),
            plan=result.get("plan"),
            reason=result.get("reason"),
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ---------------------------------------------------------------------------
# POST /billing/webhook — legacy Stripe webhook (kept for future use)
# ---------------------------------------------------------------------------


@router.post(
    "/webhook",
    response_model=StripeWebhookResponse,
    summary="Stripe webhook endpoint (legacy)",
    description="Handle Stripe webhook events with signature validation and idempotency.",
)
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(..., alias="stripe-signature"),
    db: AsyncSession = Depends(get_db),
) -> StripeWebhookResponse:
    """Handle Stripe webhook with signature validation and idempotency."""
    service = BillingService(db)
    payload = await request.body()

    try:
        result = await service.handle_stripe_webhook(payload, stripe_signature)
        return StripeWebhookResponse(
            status=result.get("status", "processed"),
            event_type=result.get("event_type"),
            event_id=result.get("event_id", ""),
            action=result.get("action"),
            workspace_id=result.get("workspace_id"),
            plan=result.get("plan"),
            reason=result.get("reason"),
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
