"""Pricing service for cost calculations."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.pricing_repo import PricingRepository


class PricingService:
    """Service for pricing operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.pricing_repo = PricingRepository(db)

    async def get_model_pricing(self, provider: str, model: str) -> dict[str, int] | None:
        """
        Get pricing for specific model.

        Returns dict with prompt_cost_per_1m_tokens and completion_cost_per_1m_tokens.
        """
        pricing = await self.pricing_repo.get_by_provider_model(provider, model)

        if not pricing:
            return None

        return {
            "prompt_cost_per_1m_tokens": pricing.prompt_cost_per_1m_tokens,
            "completion_cost_per_1m_tokens": pricing.completion_cost_per_1m_tokens,
        }

    async def calculate_cost(
        self,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> tuple[int, int, int] | None:
        """
        Calculate cost in cents for given usage.

        Returns tuple of (prompt_cost_cents, completion_cost_cents, total_cost_cents)
        or None if pricing not found.
        """
        pricing = await self.pricing_repo.get_by_provider_model(provider, model)

        if not pricing:
            return None

        return pricing.calculate_cost_cents(prompt_tokens, completion_tokens)
