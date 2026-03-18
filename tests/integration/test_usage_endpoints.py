"""Integration tests for usage explorer endpoints.

Covers:
- GET /api/v1/usage/by-model
- GET /api/v1/usage/by-feature
- GET /api/v1/usage/by-user
- GET /api/v1/usage/by-environment
- GET /api/v1/usage/by-day
- GET /api/v1/usage/by-hour
- GET /api/v1/usage/export  (CSV export)
- Auth enforcement
"""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient


# ---------------------------------------------------------------------------
# Shared mock data payloads
# ---------------------------------------------------------------------------

MOCK_USAGE_BY_MODEL = {
    "trend": [
        {
            "date": "2024-01-15",
            "provider": "openai",
            "model": "gpt-4",
            "cost_cents": 500,
            "request_count": 20,
            "total_tokens": 50_000,
        }
    ],
    "summary": [
        {
            "provider": "openai",
            "model": "gpt-4",
            "cost_cents": 10000,
            "request_count": 400,
            "total_tokens": 1_000_000,
        }
    ],
}

MOCK_USAGE_BY_FEATURE = {
    "breakdown": [
        {
            "feature": "chat",
            "cost_cents": 8000,
            "request_count": 300,
            "total_tokens": 800_000,
        },
        {
            "feature": "completion",
            "cost_cents": 2000,
            "request_count": 100,
            "total_tokens": 200_000,
        },
    ]
}

MOCK_USAGE_BY_USER = {
    "users": [
        {
            "end_user_id": "user_alice",
            "cost_cents": 3000,
            "request_count": 120,
            "total_tokens": 300_000,
        },
        {
            "end_user_id": "user_bob",
            "cost_cents": 1500,
            "request_count": 60,
            "total_tokens": 150_000,
        },
    ]
}

MOCK_USAGE_BY_ENVIRONMENT = {
    "breakdown": [
        {
            "environment": "production",
            "cost_cents": 9000,
            "request_count": 360,
            "total_tokens": 900_000,
        },
        {
            "environment": "staging",
            "cost_cents": 1000,
            "request_count": 40,
            "total_tokens": 100_000,
        },
    ]
}

MOCK_USAGE_BY_DAY = {
    "daily_usage": [
        {"date": "2024-01-14", "cost_cents": 300, "request_count": 12, "is_spike": False},
        {"date": "2024-01-15", "cost_cents": 900, "request_count": 36, "is_spike": True},
    ]
}

MOCK_USAGE_BY_HOUR = {
    "hourly_usage": [
        {"hour": 9, "request_count": 50, "cost_cents": 500, "avg_latency": 300.0},
        {"hour": 14, "request_count": 80, "cost_cents": 800, "avg_latency": 320.0},
    ],
    "insights": ["70% of usage occurs between 9 AM and 3 PM"],
}

MOCK_CSV_CONTENT = "provider,model,cost_cents,request_count,total_tokens\nopenai,gpt-4,10000,400,1000000\n"


@pytest.mark.asyncio
class TestUsageByModelEndpoint:
    """Tests for GET /usage/by-model."""

    async def test_get_usage_by_model_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-model returns 200 with trend and summary."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_model = AsyncMock(return_value=MOCK_USAGE_BY_MODEL)

            response = await client.get("/api/v1/usage/by-model", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "trend" in data
        assert "summary" in data

    async def test_get_usage_by_model_trend_shape(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-model trend items have all required fields."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_model = AsyncMock(return_value=MOCK_USAGE_BY_MODEL)

            response = await client.get("/api/v1/usage/by-model", headers=auth_headers)

        assert response.status_code == 200
        trend = response.json()["trend"]
        assert len(trend) == 1
        item = trend[0]
        for field in ("date", "provider", "model", "cost_cents", "request_count", "total_tokens"):
            assert field in item, f"Missing field in trend: {field}"

    async def test_get_usage_by_model_summary_shape(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-model summary items have all required fields."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_model = AsyncMock(return_value=MOCK_USAGE_BY_MODEL)

            response = await client.get("/api/v1/usage/by-model", headers=auth_headers)

        assert response.status_code == 200
        summary = response.json()["summary"]
        assert len(summary) == 1
        item = summary[0]
        for field in ("provider", "model", "cost_cents", "request_count", "total_tokens"):
            assert field in item, f"Missing field in summary: {field}"

    async def test_get_usage_by_model_with_date_range(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-model accepts start_date and end_date query params."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_model = AsyncMock(return_value=MOCK_USAGE_BY_MODEL)

            response = await client.get(
                "/api/v1/usage/by-model?start_date=2024-01-01&end_date=2024-01-31",
                headers=auth_headers,
            )

        assert response.status_code == 200


@pytest.mark.asyncio
class TestUsageByFeatureEndpoint:
    """Tests for GET /usage/by-feature."""

    async def test_get_usage_by_feature_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-feature returns 200 with breakdown list."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_feature = AsyncMock(return_value=MOCK_USAGE_BY_FEATURE)

            response = await client.get("/api/v1/usage/by-feature", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "breakdown" in data
        assert len(data["breakdown"]) == 2

    async def test_get_usage_by_feature_breakdown_shape(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Each feature breakdown item has feature, cost_cents, request_count, total_tokens."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_feature = AsyncMock(return_value=MOCK_USAGE_BY_FEATURE)

            response = await client.get("/api/v1/usage/by-feature", headers=auth_headers)

        assert response.status_code == 200
        item = response.json()["breakdown"][0]
        for field in ("feature", "cost_cents", "request_count", "total_tokens"):
            assert field in item, f"Missing field: {field}"

    async def test_get_usage_by_feature_values(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-feature returns correct values from mock."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_feature = AsyncMock(return_value=MOCK_USAGE_BY_FEATURE)

            response = await client.get("/api/v1/usage/by-feature", headers=auth_headers)

        data = response.json()["breakdown"]
        assert data[0]["feature"] == "chat"
        assert data[0]["cost_cents"] == 8000


@pytest.mark.asyncio
class TestUsageByUserEndpoint:
    """Tests for GET /usage/by-user."""

    async def test_get_usage_by_user_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-user returns 200 with users list."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_user = AsyncMock(return_value=MOCK_USAGE_BY_USER)

            response = await client.get("/api/v1/usage/by-user", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "users" in data
        assert len(data["users"]) == 2

    async def test_get_usage_by_user_shape(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Each user breakdown item has end_user_id, cost_cents, request_count, total_tokens."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_user = AsyncMock(return_value=MOCK_USAGE_BY_USER)

            response = await client.get("/api/v1/usage/by-user", headers=auth_headers)

        assert response.status_code == 200
        item = response.json()["users"][0]
        for field in ("end_user_id", "cost_cents", "request_count", "total_tokens"):
            assert field in item, f"Missing field: {field}"

    async def test_get_usage_by_user_values(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-user returns correct user data from mock."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_user = AsyncMock(return_value=MOCK_USAGE_BY_USER)

            response = await client.get("/api/v1/usage/by-user", headers=auth_headers)

        users = response.json()["users"]
        assert users[0]["end_user_id"] == "user_alice"
        assert users[0]["cost_cents"] == 3000


@pytest.mark.asyncio
class TestUsageByEnvironmentEndpoint:
    """Tests for GET /usage/by-environment."""

    async def test_get_usage_by_environment_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-environment returns 200 with breakdown list."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_environment = AsyncMock(
                return_value=MOCK_USAGE_BY_ENVIRONMENT
            )

            response = await client.get(
                "/api/v1/usage/by-environment", headers=auth_headers
            )

        assert response.status_code == 200
        data = response.json()
        assert "breakdown" in data
        assert len(data["breakdown"]) == 2

    async def test_get_usage_by_environment_shape(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Each environment breakdown item has environment, cost_cents, request_count, total_tokens."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_environment = AsyncMock(
                return_value=MOCK_USAGE_BY_ENVIRONMENT
            )

            response = await client.get(
                "/api/v1/usage/by-environment", headers=auth_headers
            )

        assert response.status_code == 200
        item = response.json()["breakdown"][0]
        for field in ("environment", "cost_cents", "request_count", "total_tokens"):
            assert field in item, f"Missing field: {field}"


@pytest.mark.asyncio
class TestUsageByDayEndpoint:
    """Tests for GET /usage/by-day."""

    async def test_get_usage_by_day_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-day returns 200 with daily_usage list."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_day = AsyncMock(return_value=MOCK_USAGE_BY_DAY)

            response = await client.get("/api/v1/usage/by-day", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "daily_usage" in data
        assert len(data["daily_usage"]) == 2

    async def test_get_usage_by_day_spike_indicator(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-day includes is_spike flag on spike days."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_day = AsyncMock(return_value=MOCK_USAGE_BY_DAY)

            response = await client.get("/api/v1/usage/by-day", headers=auth_headers)

        daily = response.json()["daily_usage"]
        assert daily[0]["is_spike"] is False
        assert daily[1]["is_spike"] is True


@pytest.mark.asyncio
class TestUsageByHourEndpoint:
    """Tests for GET /usage/by-hour."""

    async def test_get_usage_by_hour_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-hour returns 200 with hourly_usage and insights."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_hour = AsyncMock(return_value=MOCK_USAGE_BY_HOUR)

            response = await client.get("/api/v1/usage/by-hour", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "hourly_usage" in data
        assert "insights" in data

    async def test_get_usage_by_hour_insights_list(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/by-hour insights field is a list of strings."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_hour = AsyncMock(return_value=MOCK_USAGE_BY_HOUR)

            response = await client.get("/api/v1/usage/by-hour", headers=auth_headers)

        data = response.json()
        assert isinstance(data["insights"], list)
        assert len(data["insights"]) == 1

    async def test_get_usage_by_hour_shape(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Each hourly usage item has hour, request_count, cost_cents, avg_latency."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.get_usage_by_hour = AsyncMock(return_value=MOCK_USAGE_BY_HOUR)

            response = await client.get("/api/v1/usage/by-hour", headers=auth_headers)

        item = response.json()["hourly_usage"][0]
        for field in ("hour", "request_count", "cost_cents", "avg_latency"):
            assert field in item, f"Missing field: {field}"


@pytest.mark.asyncio
class TestUsageExportEndpoint:
    """Tests for GET /usage/export (CSV export)."""

    async def test_export_usage_csv_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/export returns 200 with text/csv content-type."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.export_usage_csv = AsyncMock(return_value=MOCK_CSV_CONTENT)

            response = await client.get(
                "/api/v1/usage/export?format=csv&view=by-model",
                headers=auth_headers,
            )

        assert response.status_code == 200
        assert "text/csv" in response.headers["content-type"]

    async def test_export_usage_csv_content_disposition(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/export sets Content-Disposition: attachment header."""
        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.export_usage_csv = AsyncMock(return_value=MOCK_CSV_CONTENT)

            response = await client.get(
                "/api/v1/usage/export?format=csv&view=by-model",
                headers=auth_headers,
            )

        assert response.status_code == 200
        content_disposition = response.headers.get("content-disposition", "")
        assert "attachment" in content_disposition
        assert "by-model" in content_disposition

    async def test_export_usage_by_user_csv(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/export?view=by-user returns CSV for user view."""
        user_csv = "end_user_id,cost_cents,request_count,total_tokens\nuser_alice,3000,120,300000\n"

        with patch("app.api.v1.usage.UsageService") as MockService:
            instance = MockService.return_value
            instance.export_usage_csv = AsyncMock(return_value=user_csv)

            response = await client.get(
                "/api/v1/usage/export?format=csv&view=by-user",
                headers=auth_headers,
            )

        assert response.status_code == 200
        assert "text/csv" in response.headers["content-type"]
        assert "by-user" in response.headers.get("content-disposition", "")

    async def test_export_usage_invalid_format_422(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/export with invalid format param returns 422."""
        response = await client.get(
            "/api/v1/usage/export?format=xlsx&view=by-model",
            headers=auth_headers,
        )

        assert response.status_code == 422

    async def test_export_usage_invalid_view_422(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /usage/export with invalid view param returns 422."""
        response = await client.get(
            "/api/v1/usage/export?format=csv&view=unknown-view",
            headers=auth_headers,
        )

        assert response.status_code == 422


@pytest.mark.asyncio
class TestUsageAuthEnforcement:
    """Tests for auth enforcement on usage endpoints."""

    async def test_usage_by_model_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /usage/by-model without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/usage/by-model")

        assert response.status_code in (401, 403)

    async def test_usage_by_user_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /usage/by-user without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/usage/by-user")

        assert response.status_code in (401, 403)

    async def test_usage_by_feature_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /usage/by-feature without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/usage/by-feature")

        assert response.status_code in (401, 403)

    async def test_usage_export_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /usage/export without auth returns 401 or 403."""
        response = await unauthenticated_client.get(
            "/api/v1/usage/export?format=csv&view=by-model"
        )

        assert response.status_code in (401, 403)
