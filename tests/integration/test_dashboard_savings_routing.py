"""Integration tests for routed_requests_today in dashboard savings endpoint.

Verifies that GET /dashboard/savings returns the routed_requests_today field
populated from the ClickHouse query.
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


def _mock_db_session(*, all_time_total: float = 100.0, month_total: float = 25.0):
    """Build a mock db session that returns savings aggregation results."""
    all_time_row = MagicMock()
    all_time_row.routing = 40.0
    all_time_row.caching = 30.0
    all_time_row.recommendation = 30.0
    all_time_row.total = all_time_total
    all_time_row.last_updated = date(2026, 3, 20)

    all_time_result = MagicMock()
    all_time_result.one.return_value = all_time_row

    month_result = MagicMock()
    month_result.scalar_one.return_value = month_total

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(side_effect=[all_time_result, month_result])
    return mock_db


@pytest.mark.asyncio
class TestDashboardSavingsRoutedRequests:
    """Tests for routed_requests_today in GET /dashboard/savings."""

    async def test_savings_includes_routed_requests_today(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /dashboard/savings should include routed_requests_today field."""
        mock_db = _mock_db_session()

        # Mock ClickHouse to return 42 routed requests today
        mock_ch = MagicMock()
        mock_ch_result = MagicMock()
        mock_ch_result.row_count = 1
        mock_ch_result.first_row = [42]
        mock_ch.query.return_value = mock_ch_result

        with patch("app.api.v1.dashboard.get_db") as mock_get_db, \
             patch("app.api.v1.dashboard.get_clickhouse_client", return_value=mock_ch):
            # Override the db dependency to return our mock
            from app.core.database import get_db as real_get_db
            from app.main import app

            async def override_db():
                return mock_db

            app.dependency_overrides[real_get_db] = override_db

            response = await client.get(
                "/api/v1/dashboard/savings",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert "routed_requests_today" in data
        assert data["routed_requests_today"] == 42

    async def test_savings_routed_requests_zero_when_no_routing(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /dashboard/savings should return 0 when no requests were routed today."""
        mock_db = _mock_db_session()

        mock_ch = MagicMock()
        mock_ch_result = MagicMock()
        mock_ch_result.row_count = 1
        mock_ch_result.first_row = [0]
        mock_ch.query.return_value = mock_ch_result

        with patch("app.api.v1.dashboard.get_db") as mock_get_db, \
             patch("app.api.v1.dashboard.get_clickhouse_client", return_value=mock_ch):
            from app.core.database import get_db as real_get_db
            from app.main import app

            async def override_db():
                return mock_db

            app.dependency_overrides[real_get_db] = override_db

            response = await client.get(
                "/api/v1/dashboard/savings",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["routed_requests_today"] == 0

    async def test_savings_routed_requests_resilient_to_clickhouse_failure(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /dashboard/savings should return 0 for routed_requests_today if ClickHouse fails."""
        mock_db = _mock_db_session()

        with patch("app.api.v1.dashboard.get_db") as mock_get_db, \
             patch("app.api.v1.dashboard.get_clickhouse_client", side_effect=Exception("CH down")):
            from app.core.database import get_db as real_get_db
            from app.main import app

            async def override_db():
                return mock_db

            app.dependency_overrides[real_get_db] = override_db

            response = await client.get(
                "/api/v1/dashboard/savings",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["routed_requests_today"] == 0

    async def test_savings_response_has_all_required_fields(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /dashboard/savings should contain all SavingsSummary fields."""
        mock_db = _mock_db_session()

        mock_ch = MagicMock()
        mock_ch_result = MagicMock()
        mock_ch_result.row_count = 1
        mock_ch_result.first_row = [10]
        mock_ch.query.return_value = mock_ch_result

        with patch("app.api.v1.dashboard.get_db") as mock_get_db, \
             patch("app.api.v1.dashboard.get_clickhouse_client", return_value=mock_ch):
            from app.core.database import get_db as real_get_db
            from app.main import app

            async def override_db():
                return mock_db

            app.dependency_overrides[real_get_db] = override_db

            response = await client.get(
                "/api/v1/dashboard/savings",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        for field in (
            "total_usd",
            "this_month_usd",
            "routing_usd",
            "caching_usd",
            "recommendation_usd",
            "routed_requests_today",
            "last_updated",
        ):
            assert field in data, f"Missing field: {field}"
