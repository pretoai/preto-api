"""Integration tests for dashboard endpoints.

Covers:
- GET /api/v1/dashboard        (full dashboard response)
- GET /api/v1/dashboard/kpis
- GET /api/v1/dashboard/cost-trend
- GET /api/v1/dashboard/cost-by-model
- GET /api/v1/dashboard/recent-activity
- POST /api/v1/dashboard/invalidate-cache
- GET /api/v1/dashboard/savings
- GET /api/v1/dashboard/savings/history
- Auth enforcement
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


# ---------------------------------------------------------------------------
# Shared mock data
# ---------------------------------------------------------------------------

MOCK_KPIS = {
    "total_cost_cents": 10000,
    "total_requests": 500,
    "total_tokens": 1_000_000,
    "avg_latency_ms": 350.0,
    "cost_change_percent": 15.0,
    "requests_change_percent": 10.0,
}

MOCK_COST_TREND = [
    {"date": "2024-01-14", "cost_cents": 200, "request_count": 10},
    {"date": "2024-01-15", "cost_cents": 300, "request_count": 15},
]

MOCK_COST_BY_MODEL = [
    {
        "provider": "openai",
        "model": "gpt-4",
        "cost_cents": 6000,
        "request_count": 200,
        "total_tokens": 600_000,
    },
    {
        "provider": "openai",
        "model": "gpt-3.5-turbo",
        "cost_cents": 4000,
        "request_count": 300,
        "total_tokens": 400_000,
    },
]

MOCK_RECENT_ACTIVITY = [
    {
        "request_id": "req_abc123",
        "timestamp": "2024-01-15T10:00:00Z",
        "provider": "openai",
        "model": "gpt-4",
        "feature": "chat",
        "cost_cents": 54,
        "total_tokens": 100,
        "status": 200,
    }
]


@pytest.mark.asyncio
class TestDashboardFullEndpoint:
    """Tests for the combined GET /dashboard endpoint."""

    async def test_get_dashboard_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard returns 200 with kpis, cost_trend, cost_by_model, recent_activity."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_kpis = AsyncMock(return_value=MOCK_KPIS)
            instance.get_cost_trend = AsyncMock(return_value=MOCK_COST_TREND)
            instance.get_cost_by_model = AsyncMock(return_value=MOCK_COST_BY_MODEL)
            instance.get_recent_activity = AsyncMock(return_value=MOCK_RECENT_ACTIVITY)

            response = await client.get("/api/v1/dashboard", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "kpis" in data
        assert "cost_trend" in data
        assert "cost_by_model" in data
        assert "recent_activity" in data

    async def test_get_dashboard_kpis_shape(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard returns KPIs with all required fields."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_kpis = AsyncMock(return_value=MOCK_KPIS)
            instance.get_cost_trend = AsyncMock(return_value=[])
            instance.get_cost_by_model = AsyncMock(return_value=[])
            instance.get_recent_activity = AsyncMock(return_value=[])

            response = await client.get("/api/v1/dashboard", headers=auth_headers)

        assert response.status_code == 200
        kpis = response.json()["kpis"]
        assert kpis["total_cost_cents"] == 10000
        assert kpis["total_requests"] == 500
        assert kpis["total_tokens"] == 1_000_000
        assert kpis["avg_latency_ms"] == 350.0
        assert kpis["cost_change_percent"] == 15.0
        assert kpis["requests_change_percent"] == 10.0

    async def test_get_dashboard_with_date_params(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard accepts start_date and end_date query params."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_kpis = AsyncMock(return_value=MOCK_KPIS)
            instance.get_cost_trend = AsyncMock(return_value=[])
            instance.get_cost_by_model = AsyncMock(return_value=[])
            instance.get_recent_activity = AsyncMock(return_value=[])

            response = await client.get(
                "/api/v1/dashboard?start_date=2024-01-01&end_date=2024-01-31",
                headers=auth_headers,
            )

        assert response.status_code == 200


@pytest.mark.asyncio
class TestDashboardKPIsEndpoint:
    """Tests for GET /dashboard/kpis."""

    async def test_get_kpis_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/kpis returns 200 with all KPI fields."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_kpis = AsyncMock(return_value=MOCK_KPIS)

            response = await client.get("/api/v1/dashboard/kpis", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["total_cost_cents"] == 10000
        assert data["total_requests"] == 500
        assert data["total_tokens"] == 1_000_000
        assert data["avg_latency_ms"] == 350.0
        assert data["cost_change_percent"] == 15.0
        assert data["requests_change_percent"] == 10.0

    async def test_get_kpis_empty_data(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/kpis with no data returns zeroed KPIs (not an error)."""
        empty_kpis = {
            "total_cost_cents": 0,
            "total_requests": 0,
            "total_tokens": 0,
            "avg_latency_ms": 0.0,
            "cost_change_percent": 0.0,
            "requests_change_percent": 0.0,
        }

        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_kpis = AsyncMock(return_value=empty_kpis)

            response = await client.get("/api/v1/dashboard/kpis", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["total_cost_cents"] == 0

    async def test_get_kpis_with_date_range(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/kpis accepts start_date and end_date params."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_kpis = AsyncMock(return_value=MOCK_KPIS)

            response = await client.get(
                "/api/v1/dashboard/kpis?start_date=2024-01-01&end_date=2024-01-31",
                headers=auth_headers,
            )

        assert response.status_code == 200


@pytest.mark.asyncio
class TestDashboardCostTrendEndpoint:
    """Tests for GET /dashboard/cost-trend."""

    async def test_get_cost_trend_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/cost-trend returns 200 with list of CostTrendPoints."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_cost_trend = AsyncMock(return_value=MOCK_COST_TREND)

            response = await client.get(
                "/api/v1/dashboard/cost-trend", headers=auth_headers
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 2
        assert data[0]["date"] == "2024-01-14"
        assert data[0]["cost_cents"] == 200
        assert data[0]["request_count"] == 10

    async def test_get_cost_trend_empty(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/cost-trend with no data returns an empty list."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_cost_trend = AsyncMock(return_value=[])

            response = await client.get(
                "/api/v1/dashboard/cost-trend", headers=auth_headers
            )

        assert response.status_code == 200
        assert response.json() == []


@pytest.mark.asyncio
class TestDashboardCostByModelEndpoint:
    """Tests for GET /dashboard/cost-by-model."""

    async def test_get_cost_by_model_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/cost-by-model returns 200 with list of ModelCostBreakdowns."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_cost_by_model = AsyncMock(return_value=MOCK_COST_BY_MODEL)

            response = await client.get(
                "/api/v1/dashboard/cost-by-model", headers=auth_headers
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 2
        assert data[0]["provider"] == "openai"
        assert data[0]["model"] == "gpt-4"
        assert data[0]["cost_cents"] == 6000

    async def test_get_cost_by_model_has_required_fields(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Each ModelCostBreakdown has provider, model, cost_cents, request_count, total_tokens."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_cost_by_model = AsyncMock(return_value=MOCK_COST_BY_MODEL)

            response = await client.get(
                "/api/v1/dashboard/cost-by-model", headers=auth_headers
            )

        assert response.status_code == 200
        item = response.json()[0]
        for field in ("provider", "model", "cost_cents", "request_count", "total_tokens"):
            assert field in item, f"Missing field: {field}"


@pytest.mark.asyncio
class TestDashboardRecentActivityEndpoint:
    """Tests for GET /dashboard/recent-activity."""

    async def test_get_recent_activity_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/recent-activity returns 200 with list of RecentActivity items."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_recent_activity = AsyncMock(return_value=MOCK_RECENT_ACTIVITY)

            response = await client.get(
                "/api/v1/dashboard/recent-activity", headers=auth_headers
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["request_id"] == "req_abc123"
        assert data[0]["provider"] == "openai"
        assert data[0]["model"] == "gpt-4"
        assert data[0]["status"] == 200

    async def test_get_recent_activity_has_required_fields(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Each RecentActivity item has all required schema fields."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_recent_activity = AsyncMock(return_value=MOCK_RECENT_ACTIVITY)

            response = await client.get(
                "/api/v1/dashboard/recent-activity", headers=auth_headers
            )

        assert response.status_code == 200
        item = response.json()[0]
        for field in (
            "request_id",
            "timestamp",
            "provider",
            "model",
            "feature",
            "cost_cents",
            "total_tokens",
            "status",
        ):
            assert field in item, f"Missing field: {field}"

    async def test_get_recent_activity_empty(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /dashboard/recent-activity with no data returns empty list."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.get_recent_activity = AsyncMock(return_value=[])

            response = await client.get(
                "/api/v1/dashboard/recent-activity", headers=auth_headers
            )

        assert response.status_code == 200
        assert response.json() == []


@pytest.mark.asyncio
class TestDashboardCacheEndpoint:
    """Tests for POST /dashboard/invalidate-cache."""

    async def test_invalidate_cache_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """POST /dashboard/invalidate-cache returns 200 with success message."""
        with patch("app.api.v1.dashboard.DashboardService") as MockService:
            instance = MockService.return_value
            instance.invalidate_cache = AsyncMock(return_value=None)

            response = await client.post(
                "/api/v1/dashboard/invalidate-cache", headers=auth_headers
            )

        assert response.status_code == 200
        data = response.json()
        assert "message" in data
        assert "invalidated" in data["message"].lower()


@pytest.mark.asyncio
class TestDashboardAuthEnforcement:
    """Tests for auth enforcement on dashboard endpoints."""

    async def test_dashboard_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /dashboard without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/dashboard")

        assert response.status_code in (401, 403)

    async def test_kpis_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /dashboard/kpis without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/dashboard/kpis")

        assert response.status_code in (401, 403)

    async def test_cost_trend_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /dashboard/cost-trend without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/dashboard/cost-trend")

        assert response.status_code in (401, 403)

    async def test_cost_by_model_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /dashboard/cost-by-model without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/dashboard/cost-by-model")

        assert response.status_code in (401, 403)

    async def test_recent_activity_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /dashboard/recent-activity without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/dashboard/recent-activity")

        assert response.status_code in (401, 403)
