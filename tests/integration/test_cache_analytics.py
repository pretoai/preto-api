"""
Integration tests for cache analytics endpoints (WS7).

Covers:
- GET /settings/cache/stats — cache hit rate calculation
- Cache savings included in stats dashboard
"""

from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient


def _make_ch_result(first_row, row_count=1):
    """Create a mock ClickHouse query result."""
    result = MagicMock()
    result.first_row = first_row
    result.row_count = row_count
    return result


@pytest.mark.asyncio
class TestCacheHitRate:
    """Tests for GET /api/v1/settings/cache/stats."""

    async def test_cache_hit_rate_calculation(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Mock ClickHouse with mixed cache_hit data, verify rate calculation."""
        mock_ch = MagicMock()

        # First query: total requests and hits (1000 total, 350 cache hits => 35%)
        # Second query: avg cost per non-cached request
        mock_ch.query.side_effect = [
            _make_ch_result([1000, 350]),
            _make_ch_result([0.025]),
        ]

        with patch(
            "app.core.clickhouse.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/settings/cache/stats",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()

        assert data["total_requests"] == 1000
        assert data["cache_hits"] == 350
        assert data["cache_misses"] == 650
        assert data["hit_rate"] == 0.35
        assert data["estimated_savings_usd"] == 8.75

    async def test_cache_hit_rate_zero_requests(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Cache stats with zero requests returns zero hit rate."""
        mock_ch = MagicMock()
        mock_ch.query.side_effect = [
            _make_ch_result([0, 0]),
            _make_ch_result([None]),
        ]

        with patch(
            "app.core.clickhouse.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/settings/cache/stats",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["total_requests"] == 0
        assert data["cache_hits"] == 0
        assert data["hit_rate"] == 0.0
        assert data["estimated_savings_usd"] == 0.0

    async def test_cache_savings_dashboard(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Verify savings summary includes cache savings data."""
        mock_ch = MagicMock()

        # Scenario: 5000 requests, 2000 cache hits (40%), avg cost $0.05
        mock_ch.query.side_effect = [
            _make_ch_result([5000, 2000]),
            _make_ch_result([0.05]),
        ]

        with patch(
            "app.core.clickhouse.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/settings/cache/stats",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()

        # estimated_savings_usd = avg_cost * cache_hits = 0.05 * 2000 = 100.0
        assert data["estimated_savings_usd"] == 100.0
        assert data["hit_rate"] == 0.4
        assert data["cache_hits"] == 2000
        assert data["cache_misses"] == 3000

    async def test_cache_stats_clickhouse_error_returns_defaults(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """When ClickHouse is unavailable, cache stats returns default zeros."""
        with patch(
            "app.core.clickhouse.get_clickhouse_client",
            side_effect=Exception("ClickHouse connection refused"),
        ):
            response = await client.get(
                "/api/v1/settings/cache/stats",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["total_requests"] == 0
        assert data["cache_hits"] == 0
        assert data["cache_misses"] == 0
        assert data["hit_rate"] == 0.0
        assert data["estimated_savings_usd"] == 0.0
