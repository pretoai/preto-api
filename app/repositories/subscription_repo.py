"""Subscription repository for data access."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payment_event import PaymentEvent
from app.models.subscription import Subscription


class SubscriptionRepository:
    """Repository for Subscription and PaymentEvent model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_active_by_workspace(self, workspace_id: int) -> Subscription | None:
        """Get the active subscription for a workspace.

        Args:
            workspace_id: Workspace ID.

        Returns:
            Active Subscription or None.
        """
        result = await self.db.execute(
            select(Subscription).where(
                Subscription.workspace_id == workspace_id,
                Subscription.status.in_(["created", "authenticated", "active"]),
            )
        )
        return result.scalar_one_or_none()

    async def get_by_provider_id(self, provider_subscription_id: str) -> Subscription | None:
        """Get a subscription by provider subscription ID.

        Args:
            provider_subscription_id: Provider's subscription ID.

        Returns:
            Subscription or None.
        """
        result = await self.db.execute(
            select(Subscription).where(
                Subscription.provider_subscription_id == provider_subscription_id
            )
        )
        return result.scalar_one_or_none()

    async def create(self, **kwargs) -> Subscription:
        """Create a new subscription record.

        Args:
            **kwargs: Subscription field values.

        Returns:
            Created Subscription.
        """
        subscription = Subscription(**kwargs)
        self.db.add(subscription)
        await self.db.flush()
        await self.db.refresh(subscription)
        return subscription

    async def update(self, subscription: Subscription, **kwargs) -> Subscription:
        """Update a subscription record.

        Args:
            subscription: Existing Subscription instance.
            **kwargs: Fields to update.

        Returns:
            Updated Subscription.
        """
        for key, value in kwargs.items():
            setattr(subscription, key, value)
        await self.db.flush()
        await self.db.refresh(subscription)
        return subscription

    async def create_payment_event(self, **kwargs) -> PaymentEvent:
        """Create a payment event log entry.

        Args:
            **kwargs: PaymentEvent field values.

        Returns:
            Created PaymentEvent.
        """
        event = PaymentEvent(**kwargs)
        self.db.add(event)
        await self.db.flush()
        await self.db.refresh(event)
        return event
