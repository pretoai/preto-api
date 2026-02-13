"""Model pricing repository."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.model_pricing import ModelPricing


class PricingRepository:
    """Repository for ModelPricing operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_by_id(self, pricing_id: int) -> ModelPricing | None:
        """Get pricing by ID."""
        result = await self.db.execute(
            select(ModelPricing).where(ModelPricing.id == pricing_id)
        )
        return result.scalar_one_or_none()

    async def get_by_provider_model(
        self,
        provider: str,
        model: str,
    ) -> ModelPricing | None:
        """Get pricing by provider and model."""
        result = await self.db.execute(
            select(ModelPricing).where(
                ModelPricing.provider == provider,
                ModelPricing.model == model,
                ModelPricing.is_active == True,  # noqa: E712
            )
        )
        return result.scalar_one_or_none()

    async def get_all_active(self) -> list[ModelPricing]:
        """Get all active model pricing."""
        result = await self.db.execute(
            select(ModelPricing)
            .where(ModelPricing.is_active == True)  # noqa: E712
            .order_by(ModelPricing.provider, ModelPricing.model)
        )
        return list(result.scalars().all())

    async def get_by_provider(self, provider: str) -> list[ModelPricing]:
        """Get all pricing for a provider."""
        result = await self.db.execute(
            select(ModelPricing)
            .where(
                ModelPricing.provider == provider,
                ModelPricing.is_active == True,  # noqa: E712
            )
            .order_by(ModelPricing.model)
        )
        return list(result.scalars().all())

    async def create(self, **kwargs) -> ModelPricing:
        """Create new pricing entry."""
        pricing = ModelPricing(**kwargs)
        self.db.add(pricing)
        await self.db.flush()
        await self.db.refresh(pricing)
        return pricing

    async def update(self, pricing: ModelPricing, **kwargs) -> ModelPricing:
        """Update pricing."""
        for key, value in kwargs.items():
            setattr(pricing, key, value)

        await self.db.flush()
        await self.db.refresh(pricing)
        return pricing

    async def delete(self, pricing: ModelPricing) -> None:
        """Soft delete pricing (mark as inactive)."""
        pricing.is_active = False
        await self.db.flush()
