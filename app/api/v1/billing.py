"""Billing endpoints with Stripe integration."""

from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.billing import BillingInfoResponse, StripeWebhookResponse
from app.services.billing_service import BillingService


class PlanChangeRequest(BaseModel):
    """Request to change plan."""

    tier: str

router = APIRouter(prefix="/billing", tags=["billing"])


@router.get(
    "",
    summary="Get billing information",
    description="Get current plan and usage details.",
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

    # Get plan limits
    from app.core.constants import PLAN_LIMITS, PlanTier
    from app.repositories.member_repo import MemberRepository

    plan_tier = PlanTier(workspace.plan)
    plan_limits = PLAN_LIMITS.get(plan_tier, {})

    # Get current month usage from ClickHouse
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

    # Get seat usage
    member_repo = MemberRepository(db)
    seats_used = await member_repo.count_workspace_members(workspace.id)

    return {
        "plan": workspace.plan,
        "usage": total_requests,
        "limit": plan_limits.get("max_requests_per_month", 10000),
        "seats": seats_used,
        "seat_limit": plan_limits.get("max_team_members", 1),
    }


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
    """Get billing information (deprecated - use GET /billing)."""
    service = BillingService(db)

    try:
        result = await service.get_billing_info(workspace.id)
        return BillingInfoResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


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
    # TODO: Implement invoice retrieval from Stripe
    # For now, return empty list
    return []


@router.post(
    "/checkout",
    summary="Create Stripe checkout session",
    description="Create a Stripe checkout session for plan upgrade.",
)
@require_permission("billing:update")
async def create_checkout_session(
    request: PlanChangeRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Create Stripe checkout session."""
    # TODO: Implement Stripe checkout session creation
    # For now, return mock URL
    return {
        "checkout_url": f"https://checkout.stripe.com/mock?tier={request.tier}",
    }


@router.post(
    "/downgrade",
    summary="Downgrade plan",
    description="Schedule plan downgrade for end of billing period.",
)
@require_permission("billing:update")
async def downgrade_plan_endpoint(
    request: PlanChangeRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Schedule plan downgrade."""
    # TODO: Implement plan downgrade scheduling
    # For now, return success
    return {
        "message": f"Downgrade to {request.tier} scheduled",
        "effective_date": "2026-03-01",
    }


@router.get(
    "/portal",
    summary="Get Stripe customer portal URL",
    description="Get URL to Stripe customer portal for payment method management.",
)
@require_permission("billing:update")
async def get_customer_portal(
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Get Stripe customer portal URL."""
    # TODO: Implement Stripe portal URL generation
    # For now, return mock URL
    return {
        "portal_url": "https://billing.stripe.com/mock",
    }


@router.post(
    "/webhook",
    response_model=StripeWebhookResponse,
    summary="Stripe webhook endpoint",
    description="Handle Stripe webhook events with signature validation and idempotency.",
)
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(..., alias="stripe-signature"),
    db: AsyncSession = Depends(get_db),
) -> StripeWebhookResponse:
    """
    Handle Stripe webhook with signature validation and idempotency.

    Processes:
    - customer.subscription.created
    - customer.subscription.updated
    - customer.subscription.deleted
    - invoice.payment_succeeded
    - invoice.payment_failed

    Uses Redis for idempotency (prevents duplicate event processing).
    Plan upgrades are immediate.
    """
    service = BillingService(db)

    # Get raw body
    payload = await request.body()

    try:
        result = await service.handle_stripe_webhook(payload, stripe_signature)
        return StripeWebhookResponse(**result)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
