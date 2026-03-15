"""Abstract base class for payment providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class SubscriptionResult:
    """Result from creating or fetching a subscription."""

    provider_subscription_id: str
    provider_customer_id: str
    status: str
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None
    cancel_at_period_end: bool = False
    metadata: dict = field(default_factory=dict)


@dataclass
class CheckoutResult:
    """Result from creating a checkout session."""

    checkout_url: str
    session_id: str
    provider_customer_id: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class WebhookEvent:
    """Parsed and verified webhook event from a payment provider."""

    event_id: str
    event_type: str
    provider_subscription_id: str | None
    provider_customer_id: str | None
    status: str | None = None
    plan_id: str | None = None
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None
    cancel_at_period_end: bool = False
    raw: dict = field(default_factory=dict)


class PaymentProvider(ABC):
    """Abstract interface for payment providers (Razorpay, Stripe, etc.)."""

    @abstractmethod
    async def create_customer(self, email: str, name: str, workspace_id: int) -> str:
        """Create a customer in the payment provider.

        Args:
            email: Customer email address.
            name: Customer display name.
            workspace_id: Internal workspace ID (stored as metadata).

        Returns:
            Provider customer ID.
        """
        ...

    @abstractmethod
    async def create_checkout(
        self,
        customer_id: str,
        plan_id: str,
        workspace_id: int,
        success_url: str,
        cancel_url: str,
    ) -> CheckoutResult:
        """Create a checkout/payment session for a subscription.

        Args:
            customer_id: Provider customer ID.
            plan_id: Provider plan/price ID.
            workspace_id: Internal workspace ID.
            success_url: Redirect URL on success.
            cancel_url: Redirect URL on cancellation.

        Returns:
            CheckoutResult with redirect URL.
        """
        ...

    @abstractmethod
    async def cancel_subscription(
        self, subscription_id: str, at_period_end: bool = True
    ) -> SubscriptionResult:
        """Cancel a subscription.

        Args:
            subscription_id: Provider subscription ID.
            at_period_end: If True, cancel at period end; if False, cancel immediately.

        Returns:
            Updated SubscriptionResult.
        """
        ...

    @abstractmethod
    async def resume_subscription(self, subscription_id: str) -> SubscriptionResult:
        """Resume a subscription that was scheduled for cancellation.

        Args:
            subscription_id: Provider subscription ID.

        Returns:
            Updated SubscriptionResult.
        """
        ...

    @abstractmethod
    def verify_webhook(self, raw_body: bytes, signature: str) -> WebhookEvent:
        """Verify webhook signature and parse the event.

        Args:
            raw_body: Raw request body bytes.
            signature: Signature header from the provider.

        Returns:
            Parsed WebhookEvent.

        Raises:
            ValueError: If signature is invalid.
        """
        ...
