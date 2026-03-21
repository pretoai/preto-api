"""
Unit tests for forecast-based alert generation (WS1).

Covers:
- Overspend alert fires when forecast projects budget exhaustion within 7 days
- No alert fires when forecast shows spend well under budget
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

from app.services.ml.forecaster import CostForecaster


def _make_daily_data(
    n_days: int,
    base_cost: float = 50.0,
    trend: float = 0.5,
    noise_std: float = 1.0,
    seed: int = 42,
) -> dict:
    """Generate synthetic daily cost data."""
    rng = np.random.RandomState(seed)
    start = datetime(2025, 1, 1)
    dates = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n_days)]
    costs = [
        max(0, base_cost + trend * i + rng.normal(0, noise_std))
        for i in range(n_days)
    ]
    return {"dates": dates, "costs": costs}


# ---------------------------------------------------------------------------
# test_forecast_overspend_alert_fires
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_forecast_overspend_alert_fires():
    """Forecast projects budget exhaustion in 7 days -- verify alert should be created.

    Scenario: workspace has a $100 monthly budget cap. With ~$65/day costs
    (high base + strong uptrend), the 7-day cumulative forecast will exceed
    the remaining budget, triggering an overspend alert.
    """
    # High-cost, increasing trend data
    data = _make_daily_data(30, base_cost=60.0, trend=1.0, noise_std=0.5)
    monthly_budget_usd = 100.0

    forecaster = CostForecaster()
    forecaster.train(data)

    # Project next 7 days
    forecast = forecaster.predict({"days": 7})

    # Calculate projected 7-day spend
    projected_7d_spend = sum(forecast["point"])

    # With base ~60 + trend*30 = ~90/day, 7-day projected spend >> $100 budget
    assert projected_7d_spend > monthly_budget_usd, (
        f"7-day projected spend ${projected_7d_spend:.2f} should exceed "
        f"budget ${monthly_budget_usd:.2f} to trigger overspend alert"
    )

    # Simulate alert logic: alert fires when projected cumulative > remaining budget
    current_month_spend = sum(data["costs"][-7:])  # last 7 days actual
    remaining_budget = monthly_budget_usd - current_month_spend

    # Even just the next day's forecast exceeds what's left
    alert_should_fire = projected_7d_spend > max(0, remaining_budget)
    assert alert_should_fire is True, "Overspend alert should fire"

    # Verify the forecast data has the expected shape
    assert len(forecast["dates"]) == 7
    assert len(forecast["point"]) == 7
    assert all(p > 0 for p in forecast["point"]), "All point forecasts should be positive"


# ---------------------------------------------------------------------------
# test_forecast_no_alert_when_under_budget
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_forecast_no_alert_when_under_budget():
    """Forecast shows ~50% budget usage -- no alert should fire.

    Scenario: workspace has a $10,000 monthly budget. With ~$5/day costs,
    the 7-day projected spend ($35) is far below the remaining budget.
    """
    # Low-cost, flat data
    data = _make_daily_data(30, base_cost=5.0, trend=0.0, noise_std=0.3)
    monthly_budget_usd = 10_000.0

    forecaster = CostForecaster()
    forecaster.train(data)

    # Project next 7 days
    forecast = forecaster.predict({"days": 7})
    projected_7d_spend = sum(forecast["point"])

    # With ~$5/day, 7-day = ~$35, far under $10,000
    current_month_spend = sum(data["costs"])
    remaining_budget = monthly_budget_usd - current_month_spend

    alert_should_fire = projected_7d_spend > remaining_budget
    assert alert_should_fire is False, (
        f"Alert should NOT fire: projected 7d spend ${projected_7d_spend:.2f} "
        f"is well under remaining budget ${remaining_budget:.2f}"
    )

    # The projected spend should represent roughly 50% or less of budget
    total_projected_monthly = current_month_spend + projected_7d_spend
    budget_utilization = total_projected_monthly / monthly_budget_usd
    assert budget_utilization < 0.5, (
        f"Budget utilization {budget_utilization:.1%} should be under 50%"
    )
