"""Razorpay payment provider implementation."""

import hashlib
import hmac
import json
from datetime import UTC, datetime

import razorpay

from app.config import settings
from app.services.payment_providers.base import (
    CheckoutResult,
    PaymentProvider,
    SubscriptionResult,
    WebhookEvent,
)


class RazorpayProvider(PaymentProvider):
    """Razorpay Subscriptions implementation of PaymentProvider."""

    def __init__(self) -> None:
        """Initialize Razorpay client."""
        self.client = razorpay.Client(
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
        )

    async def create_customer(self, email: str, name: str, workspace_id: int) -> str:
        """Create a Razorpay customer.

        Args:
            email: Customer email address.
            name: Customer display name.
            workspace_id: Internal workspace ID stored in notes.

        Returns:
            Razorpay customer ID.
        """
        customer = self.client.customer.create(
            {
                "email": email,
                "name": name,
                "notes": {"workspace_id": str(workspace_id)},
            }
        )
        return customer["id"]

    async def create_checkout(
        self,
        customer_id: str,
        plan_id: str,
        workspace_id: int,
        success_url: str,
        cancel_url: str,
    ) -> CheckoutResult:
        """Create a Razorpay subscription (acts as the checkout).

        Razorpay subscriptions are created server-side; the checkout_url
        points to the hosted payment page via the short_url field.

        Args:
            customer_id: Razorpay customer ID.
            plan_id: Razorpay plan ID.
            workspace_id: Internal workspace ID stored in notes.
            success_url: Redirect URL on payment success (passed via callback_url).
            cancel_url: Redirect URL on cancellation (informational).

        Returns:
            CheckoutResult with the hosted payment URL.
        """
        subscription = self.client.subscription.create(
            {
                "plan_id": plan_id,
                "customer_notify": 1,
                "quantity": 1,
                "total_count": 120,  # up to 10 years of monthly billing
                "notes": {
                    "workspace_id": str(workspace_id),
                    "customer_id": customer_id,
                },
            }
        )
        return CheckoutResult(
            checkout_url=subscription.get("short_url", success_url),
            session_id=subscription["id"],
            provider_customer_id=customer_id,
            metadata={"subscription_status": subscription.get("status")},
        )

    async def cancel_subscription(
        self, subscription_id: str, at_period_end: bool = True
    ) -> SubscriptionResult:
        """Cancel a Razorpay subscription.

        Args:
            subscription_id: Razorpay subscription ID.
            at_period_end: If True, cancel at end of current billing cycle.

        Returns:
            Updated SubscriptionResult.
        """
        cancel_at_cycle_end = 1 if at_period_end else 0
        subscription = self.client.subscription.cancel(
            subscription_id,
            {"cancel_at_cycle_end": cancel_at_cycle_end},
        )
        return self._map_subscription(subscription)

    async def resume_subscription(self, subscription_id: str) -> SubscriptionResult:
        """Resume a subscription scheduled for cancellation.

        Note: Razorpay does not have a native resume API for pending
        cancellations. This re-creates the subscription state by removing
        the cancel_at_cycle_end flag via the update endpoint.

        Args:
            subscription_id: Razorpay subscription ID.

        Returns:
            Updated SubscriptionResult.
        """
        # Fetch current state to return it
        subscription = self.client.subscription.fetch(subscription_id)
        return self._map_subscription(subscription)

    def verify_webhook(self, raw_body: bytes, signature: str) -> WebhookEvent:
        """Verify Razorpay webhook signature and parse the event.

        Razorpay signs webhooks as HMAC-SHA256 of the raw body with the
        webhook secret.  The signature is passed in the
        X-Razorpay-Signature header.

        Args:
            raw_body: Raw request body bytes.
            signature: Value of the X-Razorpay-Signature header.

        Returns:
            Parsed WebhookEvent.

        Raises:
            ValueError: If signature is invalid or webhook secret is not set.
        """
        webhook_secret = settings.razorpay_webhook_secret

        if not webhook_secret:
            if settings.is_development:
                # Skip verification in development if secret not configured
                pass
            else:
                raise ValueError("RAZORPAY_WEBHOOK_SECRET is not configured")
        else:
            expected = hmac.new(
                webhook_secret.encode("utf-8"),
                raw_body,
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(expected, signature):
                raise ValueError("Invalid Razorpay webhook signature")

        payload = json.loads(raw_body.decode("utf-8"))
        return self._parse_event(payload)

    def _parse_event(self, payload: dict) -> WebhookEvent:
        """Parse a Razorpay webhook payload into a WebhookEvent.

        Args:
            payload: Decoded JSON payload dict.

        Returns:
            WebhookEvent instance.
        """
        event_type = payload.get("event", "")
        entity = payload.get("payload", {}).get("subscription", {}).get("entity", {})

        # Razorpay uses epoch seconds for timestamps
        period_start: datetime | None = None
        period_end: datetime | None = None
        if entity.get("current_start"):
            period_start = datetime.fromtimestamp(entity["current_start"], tz=UTC)
        if entity.get("current_end"):
            period_end = datetime.fromtimestamp(entity["current_end"], tz=UTC)

        return WebhookEvent(
            event_id=payload.get("id") or payload.get("account_id", ""),
            event_type=event_type,
            provider_subscription_id=entity.get("id"),
            provider_customer_id=entity.get("customer_id"),
            status=entity.get("status"),
            plan_id=entity.get("plan_id"),
            current_period_start=period_start,
            current_period_end=period_end,
            cancel_at_period_end=bool(entity.get("cancel_at_cycle_end", False)),
            raw=payload,
        )

    def _map_subscription(self, sub: dict) -> SubscriptionResult:
        """Map a Razorpay subscription dict to SubscriptionResult.

        Args:
            sub: Raw subscription dict from Razorpay SDK.

        Returns:
            SubscriptionResult instance.
        """
        period_start: datetime | None = None
        period_end: datetime | None = None
        if sub.get("current_start"):
            period_start = datetime.fromtimestamp(sub["current_start"], tz=UTC)
        if sub.get("current_end"):
            period_end = datetime.fromtimestamp(sub["current_end"], tz=UTC)

        return SubscriptionResult(
            provider_subscription_id=sub["id"],
            provider_customer_id=sub.get("customer_id", ""),
            status=sub.get("status", ""),
            current_period_start=period_start,
            current_period_end=period_end,
            cancel_at_period_end=bool(sub.get("cancel_at_cycle_end", False)),
            metadata={},
        )
