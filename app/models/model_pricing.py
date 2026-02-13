"""Model pricing data for cost calculations."""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ModelPricing(Base, TimestampMixin):
    """Pricing information for LLM models."""

    __tablename__ = "model_pricing"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Model Identification
    provider: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    model: Mapped[str] = mapped_column(String(100), nullable=False, index=True)

    # Display Information
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)

    # Pricing (in cents per 1M tokens for precision)
    # Example: $10 per 1M tokens = 1000000 cents_per_1m_tokens
    prompt_cost_per_1m_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    completion_cost_per_1m_tokens: Mapped[int] = mapped_column(Integer, nullable=False)

    # Context Window
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Status
    is_active: Mapped[bool] = mapped_column(Integer, default=True, nullable=False)

    def __repr__(self) -> str:
        """String representation."""
        return f"<ModelPricing(provider={self.provider}, model={self.model})>"

    def calculate_cost_cents(
        self,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> tuple[int, int, int]:
        """
        Calculate cost in cents for given token usage.

        Args:
            prompt_tokens: Number of prompt tokens
            completion_tokens: Number of completion tokens

        Returns:
            Tuple of (prompt_cost_cents, completion_cost_cents, total_cost_cents)
        """
        # Calculate costs (convert from per-1M to actual)
        prompt_cost = (prompt_tokens * self.prompt_cost_per_1m_tokens) // 1_000_000
        completion_cost = (completion_tokens * self.completion_cost_per_1m_tokens) // 1_000_000

        return prompt_cost, completion_cost, prompt_cost + completion_cost
