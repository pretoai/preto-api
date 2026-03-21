"""
Integration tests for forecasting API endpoints.

Covers:
- GET /api/v1/forecast (30-day forecast)
- GET /api/v1/forecast/anomalies
- GET /api/v1/forecast/budget-projection (with and without budget set)
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


def _make_history(n_days: int = 30, base: float = 50.0):
    """Generate mock cost history data."""
    start = datetime(2025, 1, 1)
    dates = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n_days)]
    costs = [base + i * 0.5 for i in range(n_days)]
    return {"dates": dates, "costs": costs}


# ---------------------------------------------------------------------------
# test_get_forecast_30d
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestForecastEndpoint:
    """Tests for GET /api/v1/forecast."""

    async def test_get_forecast_30d(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /forecast returns 200 with forecast data."""
        history = _make_history(30)

        with patch(
            "app.api.v1.forecasting.get_workspace_cost_history",
            new_callable=AsyncMock,
            return_value=history,
        ):
            response = await client.get(
                "/api/v1/forecast?days=14",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert "forecast" in data
        assert len(data["forecast"]["dates"]) == 14
        assert len(data["forecast"]["point"]) == 14
        assert len(data["forecast"]["lower"]) == 14
        assert len(data["forecast"]["upper"]) == 14
        assert data["training_days"] == 30

    async def test_get_forecast_insufficient_data(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /forecast with insufficient data returns 400."""
        history = _make_history(5)

        with patch(
            "app.api.v1.forecasting.get_workspace_cost_history",
            new_callable=AsyncMock,
            return_value=history,
        ):
            response = await client.get(
                "/api/v1/forecast",
                headers=auth_headers,
            )

        assert response.status_code == 400
        assert "14 days" in response.json()["detail"]


# ---------------------------------------------------------------------------
# test_get_forecast_anomalies
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestAnomaliesEndpoint:
    """Tests for GET /api/v1/forecast/anomalies."""

    async def test_get_forecast_anomalies(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /forecast/anomalies returns anomaly list."""
        history = _make_history(30)
        # Inject a spike
        history["costs"][20] = 500.0

        with patch(
            "app.api.v1.forecasting.get_workspace_cost_history",
            new_callable=AsyncMock,
            return_value=history,
        ):
            response = await client.get(
                "/api/v1/forecast/anomalies",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert "anomalies" in data
        assert isinstance(data["anomalies"], list)

    async def test_get_forecast_anomalies_empty(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /forecast/anomalies with clean data returns empty list."""
        history = _make_history(30)

        with patch(
            "app.api.v1.forecasting.get_workspace_cost_history",
            new_callable=AsyncMock,
            return_value=history,
        ):
            response = await client.get(
                "/api/v1/forecast/anomalies",
                headers=auth_headers,
            )

        assert response.status_code == 200
        assert response.json()["anomalies"] == []


# ---------------------------------------------------------------------------
# test_budget_projection
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestBudgetProjectionEndpoint:
    """Tests for GET /api/v1/forecast/budget-projection."""

    async def test_budget_projection_exhaustion_date(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /forecast/budget-projection returns exhaustion date when budget is set."""
        # Set a budget that will be exhausted
        workspace.monthly_spend_cap = 100.0
        history = _make_history(30, base=50.0)

        with patch(
            "app.api.v1.forecasting.get_workspace_cost_history",
            new_callable=AsyncMock,
            return_value=history,
        ):
            response = await client.get(
                "/api/v1/forecast/budget-projection",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["budget_usd"] == 100.0
        assert data["projected_monthly_spend"] is not None
        # With $50+/day costs, budget exhausts quickly
        assert data["exhaustion_date"] is not None
        assert data["days_remaining"] is not None
        assert data["days_remaining"] > 0

    async def test_budget_projection_no_budget_set(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /forecast/budget-projection returns nulls when no budget set."""
        workspace.monthly_spend_cap = None

        response = await client.get(
            "/api/v1/forecast/budget-projection",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["exhaustion_date"] is None
        assert data["projected_monthly_spend"] is None

    async def test_budget_projection_zero_budget(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /forecast/budget-projection returns nulls when budget is zero."""
        workspace.monthly_spend_cap = 0

        response = await client.get(
            "/api/v1/forecast/budget-projection",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["exhaustion_date"] is None
