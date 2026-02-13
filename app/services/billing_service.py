"""Billing service with Stripe integration."""

import hashlib
import hmac
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.constants import PlanTier
from app.repositories.workspace_repo import WorkspaceRepository


class BillingService:
    """Service for billing and Stripe integration."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.workspace_repo = WorkspaceRepository(db)

    async def get_billing_info(self, workspace_id: int) -> dict:
        """
        Get billing information for workspace.

        Args:
            workspace_id: Workspace ID

        Returns:
            Dict with billing details

        Raises:
            ValueError: If workspace not found
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        # Get plan details
        from app.core.constants import PLAN_LIMITS

        plan_tier = PlanTier(workspace.plan)
        plan_limits = PLAN_LIMITS.get(plan_tier, {})

        return {
            "workspace_id": workspace_id,
            "current_plan": workspace.plan,
            "stripe_customer_id": workspace.stripe_customer_id,
            "stripe_subscription_id": workspace.stripe_subscription_id,
            "plan_limits": plan_limits,
            "billing_portal_url": self._get_billing_portal_url(
                workspace.stripe_customer_id
            ),
        }

    def _get_billing_portal_url(self, stripe_customer_id: str | None) -> str | None:
        """
        Generate Stripe billing portal URL.

        Args:
            stripe_customer_id: Stripe customer ID

        Returns:
            Billing portal URL or None
        """
        if not stripe_customer_id:
            return None

        # In production, generate actual Stripe portal URL
        # For now, return placeholder
        return f"https://billing.stripe.com/p/session/{stripe_customer_id}"

    async def handle_stripe_webhook(
        self,
        payload: bytes,
        signature: str,
    ) -> dict:
        """
        Handle Stripe webhook event with signature validation and idempotency.

        Processes:
        - customer.subscription.created
        - customer.subscription.updated
        - customer.subscription.deleted
        - invoice.payment_succeeded
        - invoice.payment_failed

        Args:
            payload: Raw webhook payload
            signature: Stripe signature header

        Returns:
            Dict with processing result

        Raises:
            ValueError: If signature invalid or event already processed
        """
        import json

        # Verify webhook signature
        if not self._verify_webhook_signature(payload, signature):
            raise ValueError("Invalid webhook signature")

        # Parse event
        event = json.loads(payload.decode())
        event_id = event["id"]
        event_type = event["type"]

        # Check idempotency (prevent duplicate processing)
        if await self._is_event_processed(event_id):
            return {
                "status": "skipped",
                "reason": "Event already processed",
                "event_id": event_id,
            }

        # Process event based on type
        result = {"status": "unknown", "event_type": event_type, "event_id": event_id}

        if event_type == "customer.subscription.created":
            result = await self._handle_subscription_created(event["data"]["object"])
        elif event_type == "customer.subscription.updated":
            result = await self._handle_subscription_updated(event["data"]["object"])
        elif event_type == "customer.subscription.deleted":
            result = await self._handle_subscription_deleted(event["data"]["object"])
        elif event_type == "invoice.payment_succeeded":
            result = await self._handle_payment_succeeded(event["data"]["object"])
        elif event_type == "invoice.payment_failed":
            result = await self._handle_payment_failed(event["data"]["object"])

        # Mark event as processed
        await self._mark_event_processed(event_id)

        return result

    def _verify_webhook_signature(self, payload: bytes, signature: str) -> bool:
        """
        Verify Stripe webhook signature.

        Args:
            payload: Raw webhook payload
            signature: Stripe signature header

        Returns:
            True if signature is valid
        """
        webhook_secret = settings.stripe_webhook_secret

        if not webhook_secret:
            # In development, skip verification
            return True

        # Extract timestamp and signatures
        parts = signature.split(",")
        timestamp = None
        signatures = []

        for part in parts:
            if part.startswith("t="):
                timestamp = part.split("=")[1]
            elif part.startswith("v1="):
                signatures.append(part.split("=")[1])

        if not timestamp or not signatures:
            return False

        # Construct signed payload
        signed_payload = f"{timestamp}.{payload.decode()}"

        # Compute expected signature
        expected_sig = hmac.new(
            webhook_secret.encode(),
            signed_payload.encode(),
            hashlib.sha256,
        ).hexdigest()

        # Compare signatures
        return any(
            hmac.compare_digest(expected_sig, sig) for sig in signatures
        )

    async def _is_event_processed(self, event_id: str) -> bool:
        """
        Check if event has already been processed (idempotency).

        Args:
            event_id: Stripe event ID

        Returns:
            True if event was already processed
        """
        from app.core.redis import get_redis

        redis_client = await get_redis()
        key = f"stripe_event:{event_id}"

        exists = await redis_client.exists(key)
        return exists > 0

    async def _mark_event_processed(self, event_id: str) -> None:
        """
        Mark event as processed (idempotency).

        Args:
            event_id: Stripe event ID
        """
        from app.core.redis import get_redis

        redis_client = await get_redis()
        key = f"stripe_event:{event_id}"

        # Store for 7 days
        await redis_client.setex(key, 604800, "processed")

    async def _handle_subscription_created(self, subscription: dict) -> dict:
        """Handle subscription created event."""
        customer_id = subscription["customer"]
        subscription_id = subscription["id"]
        plan_id = subscription["items"]["data"][0]["price"]["id"]

        # Map Stripe price ID to plan tier
        plan_map = {
            settings.stripe_price_id_pro: PlanTier.PRO.value,
            settings.stripe_price_id_business: PlanTier.BUSINESS.value,
        }
        plan = plan_map.get(plan_id, PlanTier.FREE.value)

        # Update workspace
        from sqlalchemy import select

        from app.models.workspace import Workspace

        result = await self.db.execute(
            select(Workspace).where(Workspace.stripe_customer_id == customer_id)
        )
        workspace = result.scalar_one_or_none()

        if workspace:
            await self.workspace_repo.update(
                workspace,
                plan=plan,
                stripe_subscription_id=subscription_id,
            )
            await self.db.commit()

        return {
            "status": "processed",
            "action": "subscription_created",
            "workspace_id": workspace.id if workspace else None,
            "plan": plan,
        }

    async def _handle_subscription_updated(self, subscription: dict) -> dict:
        """Handle subscription updated event."""
        customer_id = subscription["customer"]
        plan_id = subscription["items"]["data"][0]["price"]["id"]

        # Map Stripe price ID to plan tier
        plan_map = {
            settings.stripe_price_id_pro: PlanTier.PRO.value,
            settings.stripe_price_id_business: PlanTier.BUSINESS.value,
        }
        plan = plan_map.get(plan_id, PlanTier.FREE.value)

        # Update workspace plan
        from sqlalchemy import select

        from app.models.workspace import Workspace

        result = await self.db.execute(
            select(Workspace).where(Workspace.stripe_customer_id == customer_id)
        )
        workspace = result.scalar_one_or_none()

        if workspace:
            await self.workspace_repo.update(workspace, plan=plan)
            await self.db.commit()

        return {
            "status": "processed",
            "action": "subscription_updated",
            "workspace_id": workspace.id if workspace else None,
            "plan": plan,
        }

    async def _handle_subscription_deleted(self, subscription: dict) -> dict:
        """Handle subscription deleted event."""
        customer_id = subscription["customer"]

        # Downgrade to free plan
        from sqlalchemy import select

        from app.models.workspace import Workspace

        result = await self.db.execute(
            select(Workspace).where(Workspace.stripe_customer_id == customer_id)
        )
        workspace = result.scalar_one_or_none()

        if workspace:
            await self.workspace_repo.update(workspace, plan=PlanTier.FREE.value)
            await self.db.commit()

        return {
            "status": "processed",
            "action": "subscription_deleted",
            "workspace_id": workspace.id if workspace else None,
            "plan": PlanTier.FREE.value,
        }

    async def _handle_payment_succeeded(self, invoice: dict) -> dict:
        """Handle payment succeeded event."""
        # Log successful payment
        # In production, update billing history, send receipt email
        return {
            "status": "processed",
            "action": "payment_succeeded",
            "invoice_id": invoice["id"],
        }

    async def _handle_payment_failed(self, invoice: dict) -> dict:
        """Handle payment failed event."""
        # Log failed payment
        # In production, send payment failure email
        return {
            "status": "processed",
            "action": "payment_failed",
            "invoice_id": invoice["id"],
        }
