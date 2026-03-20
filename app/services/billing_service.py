"""Billing service with Razorpay integration."""

import json
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.constants import PlanTier
from app.core.plans import get_plan_config, is_downgrade, is_upgrade
from app.repositories.member_repo import MemberRepository
from app.repositories.subscription_repo import SubscriptionRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.services.payment_providers import get_payment_provider


class BillingService:
    """Service for billing and payment provider integration."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.workspace_repo = WorkspaceRepository(db)
        self.subscription_repo = SubscriptionRepository(db)
        self.member_repo = MemberRepository(db)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def create_checkout(
        self,
        workspace_id: int,
        target_plan: str,
        owner_email: str,
        owner_name: str,
    ) -> dict:
        """Create a Razorpay checkout session for a plan upgrade.

        Creates a Razorpay customer (or reuses existing) and returns a
        hosted payment URL where the user can complete their subscription.

        Args:
            workspace_id: Workspace ID.
            target_plan: Desired plan tier (e.g. "pro", "business").
            owner_email: Workspace owner email for customer creation.
            owner_name: Workspace owner name for customer creation.

        Returns:
            Dict with checkout_url and session_id.

        Raises:
            ValueError: If workspace not found or plan is invalid.
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        try:
            plan_config = get_plan_config(target_plan)
        except ValueError:
            raise ValueError(f"Unknown plan: {target_plan}")

        if plan_config.tier == PlanTier.FREE:
            raise ValueError("Cannot checkout for free plan; use downgrade endpoint instead")

        provider_name = settings.default_payment_provider
        provider = get_payment_provider(provider_name)

        # Map plan tier to provider plan ID
        plan_id = self._get_provider_plan_id(provider_name, target_plan)
        if not plan_id:
            raise ValueError(f"No provider plan ID configured for {target_plan} on {provider_name}")

        # Get or create provider customer
        customer_id = workspace.razorpay_customer_id
        if not customer_id:
            customer_id = await provider.create_customer(
                email=owner_email,
                name=owner_name,
                workspace_id=workspace_id,
            )
            await self.workspace_repo.update(workspace, razorpay_customer_id=customer_id)
            await self.db.commit()
            await self.db.refresh(workspace)

        result = await provider.create_checkout(
            customer_id=customer_id,
            plan_id=plan_id,
            workspace_id=workspace_id,
            success_url=settings.frontend_billing_success_url,
            cancel_url=settings.frontend_billing_cancel_url,
        )

        return {
            "checkout_url": result.checkout_url,
            "session_id": result.session_id,
            "provider": provider_name,
        }

    async def schedule_downgrade(self, workspace_id: int, target_plan: str) -> dict:
        """Schedule a plan downgrade at the end of the current billing period.

        Cancels the active subscription with `cancel_at_period_end=True`
        so the workspace keeps its current plan until the paid period ends.

        Args:
            workspace_id: Workspace ID.
            target_plan: Target plan tier to downgrade to.

        Returns:
            Dict with status and effective_date.

        Raises:
            ValueError: If workspace not found or no active subscription.
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        if not is_downgrade(workspace.plan, target_plan):
            raise ValueError(
                f"Target plan '{target_plan}' is not a downgrade from '{workspace.plan}'"
            )

        subscription = await self.subscription_repo.get_active_by_workspace(workspace_id)
        if not subscription:
            # No active paid subscription — downgrade immediately to free
            await self.workspace_repo.update(
                workspace,
                plan=target_plan,
                plan_updated_at=datetime.now(UTC),
            )
            await self.db.commit()
            return {
                "status": "immediate",
                "message": f"Downgraded to {target_plan} (no active subscription)",
                "plan": target_plan,
            }

        provider = get_payment_provider(subscription.provider)
        result = await provider.cancel_subscription(
            subscription.provider_subscription_id, at_period_end=True
        )

        await self.subscription_repo.update(
            subscription,
            status=result.status,
            cancel_at_period_end=True,
        )
        await self.db.commit()

        effective_date = (
            result.current_period_end.isoformat()
            if result.current_period_end
            else "end of billing period"
        )

        return {
            "status": "scheduled",
            "message": f"Downgrade to {target_plan} scheduled",
            "plan": target_plan,
            "effective_date": effective_date,
        }

    async def cancel_scheduled_downgrade(self, workspace_id: int) -> dict:
        """Cancel a previously scheduled downgrade (resume subscription).

        Args:
            workspace_id: Workspace ID.

        Returns:
            Dict with status and current plan.

        Raises:
            ValueError: If workspace not found or no scheduled downgrade.
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        subscription = await self.subscription_repo.get_active_by_workspace(workspace_id)
        if not subscription or not subscription.cancel_at_period_end:
            raise ValueError("No scheduled downgrade found")

        provider = get_payment_provider(subscription.provider)
        result = await provider.resume_subscription(subscription.provider_subscription_id)

        await self.subscription_repo.update(
            subscription,
            status=result.status,
            cancel_at_period_end=False,
        )
        await self.db.commit()

        return {
            "status": "resumed",
            "message": "Scheduled downgrade cancelled",
            "plan": workspace.plan,
        }

    async def get_billing_info(self, workspace_id: int) -> dict:
        """Get billing information for a workspace.

        Args:
            workspace_id: Workspace ID.

        Returns:
            Dict with billing details.

        Raises:
            ValueError: If workspace not found.
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        from app.core.constants import PLAN_LIMITS

        plan_tier = PlanTier(workspace.plan)
        plan_limits = PLAN_LIMITS.get(plan_tier, {})

        subscription = await self.subscription_repo.get_active_by_workspace(workspace_id)
        seats_used = await self.member_repo.count_workspace_members(workspace_id)

        sub_info: dict = {}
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
            "workspace_id": workspace_id,
            "current_plan": workspace.plan,
            "stripe_customer_id": workspace.stripe_customer_id,
            "stripe_subscription_id": workspace.stripe_subscription_id,
            "razorpay_customer_id": workspace.razorpay_customer_id,
            "plan_limits": plan_limits,
            "billing_portal_url": self._get_billing_portal_url(workspace.stripe_customer_id),
            "subscription": sub_info,
            "seats_used": seats_used,
            "seats_limit": plan_limits.get("max_team_members", 1),
        }

    async def process_webhook(
        self,
        provider_name: str,
        payload: dict,
        raw_body: bytes,
        signature: str,
    ) -> dict:
        """Process a webhook event from a payment provider.

        Verifies the webhook signature, checks idempotency via Redis,
        and dispatches to the appropriate handler.

        Args:
            provider_name: Provider name ("razorpay" or "stripe").
            payload: Parsed JSON payload (may be empty; raw_body is canonical).
            raw_body: Raw request body for signature verification.
            signature: Webhook signature header value.

        Returns:
            Dict with processing result.

        Raises:
            ValueError: If signature is invalid.
        """
        provider = get_payment_provider(provider_name)

        # Verify + parse
        event = provider.verify_webhook(raw_body, signature)

        # Idempotency check
        if await self._is_event_processed(provider_name, event.event_id):
            return {
                "status": "skipped",
                "reason": "Event already processed",
                "event_id": event.event_id,
                "event_type": event.event_type,
            }

        result: dict = {"status": "unknown", "event_type": event.event_type, "event_id": event.event_id}

        try:
            # Razorpay subscription lifecycle events
            if event.event_type in (
                "subscription.activated",
                "subscription.authenticated",
                "subscription.charged",
            ):
                result = await self._handle_subscription_activated(event)
            elif event.event_type == "subscription.updated":
                result = await self._handle_subscription_updated(event)
            elif event.event_type in ("subscription.cancelled", "subscription.completed"):
                result = await self._handle_subscription_cancelled(event)
            elif event.event_type == "subscription.halted":
                result = await self._handle_subscription_halted(event)
            elif event.event_type == "payment.captured":
                result = {
                    "status": "processed",
                    "action": "payment_captured",
                    "event_type": event.event_type,
                    "event_id": event.event_id,
                }
            elif event.event_type == "payment.failed":
                result = {
                    "status": "processed",
                    "action": "payment_failed",
                    "event_type": event.event_type,
                    "event_id": event.event_id,
                }
            else:
                result = {
                    "status": "ignored",
                    "action": "unhandled_event",
                    "event_type": event.event_type,
                    "event_id": event.event_id,
                }

            # Log event in DB
            workspace_id = result.get("workspace_id")
            if workspace_id:
                sub = await self.subscription_repo.get_by_provider_id(
                    event.provider_subscription_id or ""
                )
                await self.subscription_repo.create_payment_event(
                    workspace_id=workspace_id,
                    subscription_id=sub.id if sub else None,
                    provider=provider_name,
                    provider_event_id=event.event_id,
                    event_type=event.event_type,
                    status=result.get("status", "processed"),
                    action=result.get("action"),
                    raw_payload=json.dumps(event.raw)[:10000],
                )
                await self.db.commit()

        except Exception as exc:
            await self.db.rollback()
            raise exc

        # Mark idempotency key
        await self._mark_event_processed(provider_name, event.event_id)

        return result

    # ------------------------------------------------------------------
    # Webhook handlers
    # ------------------------------------------------------------------

    async def _handle_subscription_activated(self, event) -> dict:
        """Handle subscription.activated / subscription.charged events."""
        if not event.provider_subscription_id:
            return {"status": "ignored", "reason": "No subscription ID in event", "event_type": event.event_type, "event_id": event.event_id}

        # Find workspace via existing subscription record
        subscription = await self.subscription_repo.get_by_provider_id(
            event.provider_subscription_id
        )

        if subscription:
            workspace_id = subscription.workspace_id
            workspace = await self.workspace_repo.get_by_id(workspace_id)
        else:
            # No record yet — try to locate workspace via razorpay_customer_id
            workspace = await self._get_workspace_by_customer_id(event.provider_customer_id)
            workspace_id = workspace.id if workspace else None

        if not workspace or not workspace_id:
            return {
                "status": "ignored",
                "reason": "Workspace not found for subscription",
                "event_type": event.event_type,
                "event_id": event.event_id,
            }

        # Resolve plan tier from provider plan ID
        plan = self._resolve_plan_from_provider_plan_id("razorpay", event.plan_id or "")

        if subscription:
            await self.subscription_repo.update(
                subscription,
                status=event.status or "active",
                plan=plan,
                provider_plan_id=event.plan_id or subscription.provider_plan_id,
                current_period_start=event.current_period_start,
                current_period_end=event.current_period_end,
                cancel_at_period_end=event.cancel_at_period_end,
            )
        else:
            subscription = await self.subscription_repo.create(
                workspace_id=workspace_id,
                provider="razorpay",
                provider_subscription_id=event.provider_subscription_id,
                provider_customer_id=event.provider_customer_id or "",
                provider_plan_id=event.plan_id or "",
                plan=plan,
                status=event.status or "active",
                current_period_start=event.current_period_start,
                current_period_end=event.current_period_end,
                cancel_at_period_end=event.cancel_at_period_end,
            )

        # Upgrade workspace plan
        if is_upgrade(workspace.plan, plan) or workspace.plan != plan:
            await self.workspace_repo.update(
                workspace,
                plan=plan,
                plan_updated_at=datetime.now(UTC),
            )

        await self.db.commit()
        await self._invalidate_workspace_cache(workspace_id)

        return {
            "status": "processed",
            "action": "subscription_activated",
            "workspace_id": workspace_id,
            "plan": plan,
            "event_type": event.event_type,
            "event_id": event.event_id,
        }

    async def _handle_subscription_updated(self, event) -> dict:
        """Handle subscription.updated events."""
        if not event.provider_subscription_id:
            return {"status": "ignored", "reason": "No subscription ID", "event_type": event.event_type, "event_id": event.event_id}

        subscription = await self.subscription_repo.get_by_provider_id(
            event.provider_subscription_id
        )
        if not subscription:
            return {"status": "ignored", "reason": "Subscription not found", "event_type": event.event_type, "event_id": event.event_id}

        plan = self._resolve_plan_from_provider_plan_id("razorpay", event.plan_id or "")

        await self.subscription_repo.update(
            subscription,
            status=event.status or subscription.status,
            plan=plan,
            current_period_start=event.current_period_start or subscription.current_period_start,
            current_period_end=event.current_period_end or subscription.current_period_end,
            cancel_at_period_end=event.cancel_at_period_end,
        )

        workspace = await self.workspace_repo.get_by_id(subscription.workspace_id)
        if workspace and workspace.plan != plan:
            await self.workspace_repo.update(
                workspace, plan=plan, plan_updated_at=datetime.now(UTC)
            )

        await self.db.commit()
        await self._invalidate_workspace_cache(subscription.workspace_id)

        return {
            "status": "processed",
            "action": "subscription_updated",
            "workspace_id": subscription.workspace_id,
            "plan": plan,
            "event_type": event.event_type,
            "event_id": event.event_id,
        }

    async def _handle_subscription_cancelled(self, event) -> dict:
        """Handle subscription.cancelled / subscription.completed events."""
        if not event.provider_subscription_id:
            return {"status": "ignored", "reason": "No subscription ID", "event_type": event.event_type, "event_id": event.event_id}

        subscription = await self.subscription_repo.get_by_provider_id(
            event.provider_subscription_id
        )
        if not subscription:
            return {"status": "ignored", "reason": "Subscription not found", "event_type": event.event_type, "event_id": event.event_id}

        await self.subscription_repo.update(
            subscription,
            status="cancelled",
            cancelled_at=datetime.now(UTC),
            cancel_at_period_end=False,
        )

        workspace = await self.workspace_repo.get_by_id(subscription.workspace_id)
        if workspace:
            await self.workspace_repo.update(
                workspace,
                plan=PlanTier.FREE.value,
                plan_updated_at=datetime.now(UTC),
            )

        await self.db.commit()
        await self._invalidate_workspace_cache(subscription.workspace_id)

        return {
            "status": "processed",
            "action": "subscription_cancelled",
            "workspace_id": subscription.workspace_id,
            "plan": PlanTier.FREE.value,
            "event_type": event.event_type,
            "event_id": event.event_id,
        }

    async def _handle_subscription_halted(self, event) -> dict:
        """Handle subscription.halted (payment failure) events."""
        if not event.provider_subscription_id:
            return {"status": "ignored", "reason": "No subscription ID", "event_type": event.event_type, "event_id": event.event_id}

        subscription = await self.subscription_repo.get_by_provider_id(
            event.provider_subscription_id
        )
        if not subscription:
            return {"status": "ignored", "reason": "Subscription not found", "event_type": event.event_type, "event_id": event.event_id}

        await self.subscription_repo.update(subscription, status="halted")
        await self.db.commit()

        return {
            "status": "processed",
            "action": "subscription_halted",
            "workspace_id": subscription.workspace_id,
            "event_type": event.event_type,
            "event_id": event.event_id,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _get_workspace_by_customer_id(self, customer_id: str | None):
        """Find workspace by Razorpay customer ID."""
        if not customer_id:
            return None
        from sqlalchemy import select

        from app.models.workspace import Workspace

        result = await self.db.execute(
            select(Workspace).where(Workspace.razorpay_customer_id == customer_id)
        )
        return result.scalar_one_or_none()

    def _get_provider_plan_id(self, provider: str, plan: str) -> str | None:
        """Return the provider plan ID for a given internal plan tier."""
        if provider == "razorpay":
            return {
                "pro": settings.razorpay_plan_id_pro,
                "business": settings.razorpay_plan_id_business,
                "scale": settings.razorpay_plan_id_scale,
            }.get(plan)
        elif provider == "stripe":
            return {
                "pro": settings.stripe_price_id_pro,
                "business": settings.stripe_price_id_business,
            }.get(plan)
        return None

    def _resolve_plan_from_provider_plan_id(self, provider: str, provider_plan_id: str) -> str:
        """Map a provider plan ID back to an internal PlanTier value."""
        if provider == "razorpay":
            plan_map = {
                settings.razorpay_plan_id_pro: PlanTier.PRO.value,
                settings.razorpay_plan_id_business: PlanTier.BUSINESS.value,
                settings.razorpay_plan_id_scale: PlanTier.SCALE.value,
            }
        else:
            plan_map = {
                settings.stripe_price_id_pro: PlanTier.PRO.value,
                settings.stripe_price_id_business: PlanTier.BUSINESS.value,
            }
        return plan_map.get(provider_plan_id, PlanTier.FREE.value)

    def _get_billing_portal_url(self, stripe_customer_id: str | None) -> str | None:
        """Generate Stripe billing portal URL (kept for backward compat)."""
        if not stripe_customer_id:
            return None
        return f"https://billing.stripe.com/p/session/{stripe_customer_id}"

    async def _is_event_processed(self, provider: str, event_id: str) -> bool:
        """Check idempotency via Redis."""
        from app.core.redis import get_redis

        redis_client = await get_redis()
        key = f"razorpay_event:{event_id}" if provider == "razorpay" else f"stripe_event:{event_id}"
        exists = await redis_client.exists(key)
        return exists > 0

    async def _mark_event_processed(self, provider: str, event_id: str) -> None:
        """Mark event as processed in Redis (7-day TTL)."""
        from app.core.redis import get_redis

        redis_client = await get_redis()
        key = f"razorpay_event:{event_id}" if provider == "razorpay" else f"stripe_event:{event_id}"
        await redis_client.setex(key, 604800, "processed")

    async def _invalidate_workspace_cache(self, workspace_id: int) -> None:
        """Invalidate workspace cache in Redis."""
        from app.core.redis import get_redis

        redis_client = await get_redis()
        pattern = f"workspace:{workspace_id}:*"
        keys = await redis_client.keys(pattern)
        if keys:
            await redis_client.delete(*keys)

    # ------------------------------------------------------------------
    # Legacy Stripe webhook handler (kept for backward compat)
    # ------------------------------------------------------------------

    async def handle_stripe_webhook(self, payload: bytes, signature: str) -> dict:
        """Handle Stripe webhook (legacy endpoint, kept for backward compat).

        Args:
            payload: Raw webhook payload.
            signature: Stripe signature header.

        Returns:
            Dict with processing result.
        """
        import hashlib
        import hmac as hmac_module
        import json as json_mod

        webhook_secret = settings.stripe_webhook_secret

        if webhook_secret:
            parts = signature.split(",")
            timestamp = None
            signatures = []
            for part in parts:
                if part.startswith("t="):
                    timestamp = part.split("=")[1]
                elif part.startswith("v1="):
                    signatures.append(part.split("=")[1])

            if not timestamp or not signatures:
                raise ValueError("Invalid webhook signature")

            signed_payload = f"{timestamp}.{payload.decode()}"
            expected_sig = hmac_module.new(
                webhook_secret.encode(),
                signed_payload.encode(),
                hashlib.sha256,
            ).hexdigest()

            if not any(hmac_module.compare_digest(expected_sig, sig) for sig in signatures):
                raise ValueError("Invalid webhook signature")

        event = json_mod.loads(payload.decode())
        event_id = event["id"]
        event_type = event["type"]

        if await self._is_event_processed("stripe", event_id):
            return {
                "status": "skipped",
                "reason": "Event already processed",
                "event_id": event_id,
                "event_type": event_type,
            }

        result: dict = {"status": "unknown", "event_type": event_type, "event_id": event_id}

        if event_type == "customer.subscription.created":
            result = await self._handle_stripe_subscription_created(event["data"]["object"])
        elif event_type == "customer.subscription.updated":
            result = await self._handle_stripe_subscription_updated(event["data"]["object"])
        elif event_type == "customer.subscription.deleted":
            result = await self._handle_stripe_subscription_deleted(event["data"]["object"])
        elif event_type == "invoice.payment_succeeded":
            result = {"status": "processed", "action": "payment_succeeded", "invoice_id": event["data"]["object"]["id"], "event_type": event_type, "event_id": event_id}
        elif event_type == "invoice.payment_failed":
            result = {"status": "processed", "action": "payment_failed", "invoice_id": event["data"]["object"]["id"], "event_type": event_type, "event_id": event_id}

        await self._mark_event_processed("stripe", event_id)
        return result

    async def _handle_stripe_subscription_created(self, subscription: dict) -> dict:
        """Handle Stripe subscription created."""
        from sqlalchemy import select

        from app.models.workspace import Workspace

        customer_id = subscription["customer"]
        subscription_id = subscription["id"]
        plan_id = subscription["items"]["data"][0]["price"]["id"]
        plan = self._resolve_plan_from_provider_plan_id("stripe", plan_id)

        result = await self.db.execute(
            select(Workspace).where(Workspace.stripe_customer_id == customer_id)
        )
        workspace = result.scalar_one_or_none()

        if workspace:
            await self.workspace_repo.update(
                workspace,
                plan=plan,
                stripe_subscription_id=subscription_id,
                plan_updated_at=datetime.now(UTC),
            )
            await self.db.commit()

        return {
            "status": "processed",
            "action": "subscription_created",
            "workspace_id": workspace.id if workspace else None,
            "plan": plan,
            "event_type": "customer.subscription.created",
            "event_id": subscription_id,
        }

    async def _handle_stripe_subscription_updated(self, subscription: dict) -> dict:
        """Handle Stripe subscription updated."""
        from sqlalchemy import select

        from app.models.workspace import Workspace

        customer_id = subscription["customer"]
        plan_id = subscription["items"]["data"][0]["price"]["id"]
        plan = self._resolve_plan_from_provider_plan_id("stripe", plan_id)

        result = await self.db.execute(
            select(Workspace).where(Workspace.stripe_customer_id == customer_id)
        )
        workspace = result.scalar_one_or_none()

        if workspace:
            await self.workspace_repo.update(workspace, plan=plan, plan_updated_at=datetime.now(UTC))
            await self.db.commit()

        return {
            "status": "processed",
            "action": "subscription_updated",
            "workspace_id": workspace.id if workspace else None,
            "plan": plan,
            "event_type": "customer.subscription.updated",
            "event_id": subscription["id"],
        }

    async def _handle_stripe_subscription_deleted(self, subscription: dict) -> dict:
        """Handle Stripe subscription deleted."""
        from sqlalchemy import select

        from app.models.workspace import Workspace

        customer_id = subscription["customer"]

        result = await self.db.execute(
            select(Workspace).where(Workspace.stripe_customer_id == customer_id)
        )
        workspace = result.scalar_one_or_none()

        if workspace:
            await self.workspace_repo.update(
                workspace,
                plan=PlanTier.FREE.value,
                plan_updated_at=datetime.now(UTC),
            )
            await self.db.commit()

        return {
            "status": "processed",
            "action": "subscription_deleted",
            "workspace_id": workspace.id if workspace else None,
            "plan": PlanTier.FREE.value,
            "event_type": "customer.subscription.deleted",
            "event_id": subscription["id"],
        }
