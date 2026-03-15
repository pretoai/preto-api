"""Stripe payment provider stub (not yet implemented)."""

from app.services.payment_providers.base import (
    CheckoutResult,
    PaymentProvider,
    SubscriptionResult,
    WebhookEvent,
)


class StripeProvider(PaymentProvider):
    """Stripe implementation — stub only, not yet implemented."""

    async def create_customer(self, email: str, name: str, workspace_id: int) -> str:
        raise NotImplementedError("Stripe provider not yet implemented")

    async def create_checkout(
        self,
        customer_id: str,
        plan_id: str,
        workspace_id: int,
        success_url: str,
        cancel_url: str,
    ) -> CheckoutResult:
        raise NotImplementedError("Stripe provider not yet implemented")

    async def cancel_subscription(
        self, subscription_id: str, at_period_end: bool = True
    ) -> SubscriptionResult:
        raise NotImplementedError("Stripe provider not yet implemented")

    async def resume_subscription(self, subscription_id: str) -> SubscriptionResult:
        raise NotImplementedError("Stripe provider not yet implemented")

    def verify_webhook(self, raw_body: bytes, signature: str) -> WebhookEvent:
        raise NotImplementedError("Stripe provider not yet implemented")
