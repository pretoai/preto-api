"""Daily savings tracking model."""

from datetime import date

from sqlalchemy import Date, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class DailySavings(Base, TimestampMixin):
    """Daily aggregated savings per workspace."""

    __tablename__ = "daily_savings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    # Date of savings
    savings_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Savings breakdown by source (in USD)
    routing_savings_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    caching_savings_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    recommendation_savings_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_savings_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Context
    source: Mapped[str] = mapped_column(String(50), default="aggregation", nullable=False)

    def __repr__(self) -> str:
        return f"<DailySavings(workspace_id={self.workspace_id}, date={self.savings_date}, total=${self.total_savings_usd:.4f})>"
