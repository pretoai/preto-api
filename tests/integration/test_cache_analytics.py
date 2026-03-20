"""
Integration tests for cache analytics endpoints (WS7).

Covers:
- GET /settings/cache/stats — cache hit rate calculation
- Cache savings included in stats dashboard
"""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestCacheHitRate:
    """Tests for GET /api/v1/settings/cache/stats."""

    async def test_cache_hit_rate_calculation(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Mock ClickHouse with mixed cache_hit data, verify rate calculation."""
        # Mock the async get_clickhouse function used by the cache stats endpoint
        mock_ch = AsyncMock()

        # First query: total requests and hits
        # 1000 total, 350 cache hits => 35% hit rate
        mock_ch.execute.side_effect = [
            [(1000, 350)],       # SELECT count(*), countIf(cache_hit)
            [(0.025,)],          # SELECT avg(cost_usd) for non-cached requests
        ]

        with patch(
            "app.api.v1.settings.get_clickhouse",
            new_callable=AsyncMock,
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
        # 350 / 1000 = 0.35
        assert data["hit_rate"] == 0.35
        # Savings = avg_cost * hits = 0.025 * 350 = 8.75
        assert data["estimated_savings_usd"] == 8.75

    async def test_cache_hit_rate_zero_requests(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Cache stats with zero requests returns zero hit rate."""
        mock_ch = AsyncMock()
        mock_ch.execute.side_effect = [
            [(0, 0)],    # No requests
            [(None,)],   # No avg cost
        ]

        with patch(
            "app.api.v1.settings.get_clickhouse",
            new_callable=AsyncMock,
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
        mock_ch = AsyncMock()

        # Scenario: 5000 requests, 2000 cache hits (40%), avg cost $0.05
        mock_ch.execute.side_effect = [
            [(5000, 2000)],   # total=5000, hits=2000
            [(0.05,)],        # avg cost per non-cached request
        ]

        with patch(
            "app.api.v1.settings.get_clickhouse",
            new_callable=AsyncMock,
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/settings/cache/stats",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()

        # Verify the savings calculation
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
            "app.api.v1.settings.get_clickhouse",
            new_callable=AsyncMock,
            side_effect=Exception("ClickHouse connection refused"),
        ):
            response = await client.get(
                "/api/v1/settings/cache/stats",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        # Falls back to empty CacheStatsResponse
        assert data["total_requests"] == 0
        assert data["cache_hits"] == 0
        assert data["cache_misses"] == 0
        assert data["hit_rate"] == 0.0
        assert data["estimated_savings_usd"] == 0.0
