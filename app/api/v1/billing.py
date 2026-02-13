"""Billing endpoints with Stripe integration."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.workspace import Workspace
from app.schemas.billing import BillingInfoResponse, StripeWebhookResponse
from app.services.billing_service import BillingService

router = APIRouter(prefix="/billing", tags=["billing"])


@router.get(
    "/info",
    response_model=BillingInfoResponse,
    summary="Get billing information",
    description="Get current plan and billing details.",
)
@require_permission("workspace:read")
async def get_billing_info(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> BillingInfoResponse:
    """Get billing information."""
    service = BillingService(db)

    try:
        result = await service.get_billing_info(workspace.id)
        return BillingInfoResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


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
