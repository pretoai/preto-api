"""Cost forecast persistence model."""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CostForecast(Base):
    """Persisted daily cost forecast per workspace."""

    __tablename__ = "cost_forecasts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "generated_at", "forecast_date", name="uq_cost_forecast_ws_generated_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False)
    predicted_usd: Mapped[float] = mapped_column(Float, nullable=False)
    lower_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    upper_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Filled retroactively when actual spend is known
    actual_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    def __repr__(self) -> str:
        return f"<CostForecast(ws={self.workspace_id}, date={self.forecast_date}, predicted=${self.predicted_usd:.2f})>"
