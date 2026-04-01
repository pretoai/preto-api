"""Dashboard service with Redis caching."""

from datetime import date, timedelta
from typing import Any

from app.core.redis import delete_cache_pattern, get_cache, set_cache
from app.repositories.analytics_repo import AnalyticsRepository


class DashboardService:
    """Service for dashboard data with caching."""

    def __init__(self):
        """Initialize service."""
        self.analytics_repo = AnalyticsRepository()

    async def get_kpis(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """
        Get key performance indicators for workspace.

        Cached for 5 minutes for performance.

        Returns:
            Dict with total_cost, total_requests, total_tokens, avg_latency,
            and month_over_month comparisons
        """
        cache_key = f"dashboard:kpis:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Calculate current period KPIs
        total_cost = await self.analytics_repo.get_total_cost(
            workspace_id,
            start_date,
            end_date,
        )

        total_requests = await self.analytics_repo.get_total_requests(
            workspace_id,
            start_date,
            end_date,
        )

        all_time_requests = await self.analytics_repo.get_all_time_request_count(workspace_id)

        total_tokens = await self.analytics_repo.get_total_tokens(
            workspace_id,
            start_date,
            end_date,
        )

        avg_latency = await self.analytics_repo.get_average_latency(
            workspace_id,
            start_date,
            end_date,
        )

        # Calculate previous period for comparison (month-over-month)
        days_diff = (end_date - start_date).days + 1
        prev_start_date = start_date - timedelta(days=days_diff)
        prev_end_date = start_date - timedelta(days=1)

        prev_cost = await self.analytics_repo.get_total_cost(
            workspace_id,
            prev_start_date,
            prev_end_date,
        )

        prev_requests = await self.analytics_repo.get_total_requests(
            workspace_id,
            prev_start_date,
            prev_end_date,
        )

        # Calculate percentage changes
        cost_change = self._calculate_percentage_change(prev_cost, total_cost)
        requests_change = self._calculate_percentage_change(prev_requests, total_requests)

        result = {
            "total_cost_cents": total_cost,
            "total_requests": total_requests,
            "all_time_requests": all_time_requests,
            "total_tokens": total_tokens,
            "avg_latency_ms": avg_latency,
            "cost_change_percent": cost_change,
            "requests_change_percent": requests_change,
        }

        # Cache for 5 minutes
        await set_cache(cache_key, result, ttl=300)

        return result

    async def get_cost_trend(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Get daily cost trend.

        Cached for 10 minutes.
        """
        cache_key = f"dashboard:cost_trend:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        result = await self.analytics_repo.get_cost_by_day(
            workspace_id,
            start_date,
            end_date,
        )

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    async def get_cost_by_model(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Get cost breakdown by model.

        Cached for 10 minutes.
        """
        cache_key = f"dashboard:cost_by_model:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        result = await self.analytics_repo.get_cost_by_model(
            workspace_id,
            start_date,
            end_date,
        )

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    async def get_recent_activity(
        self,
        workspace_id: int,
    ) -> list[dict[str, Any]]:
        """
        Get recent requests for activity feed.

        Cached for 1 minute (real-time-ish).
        """
        cache_key = f"dashboard:recent_activity:{workspace_id}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        result = await self.analytics_repo.get_recent_requests(
            workspace_id,
            limit=10,
        )

        # Cache for 1 minute
        await set_cache(cache_key, result, ttl=60)

        return result

    async def invalidate_cache(self, workspace_id: int) -> None:
        """Invalidate all dashboard cache for workspace."""
        await delete_cache_pattern(f"dashboard:*:{workspace_id}:*")
        await delete_cache_pattern(f"dashboard:*:{workspace_id}")

    def _calculate_percentage_change(self, old_value: int, new_value: int) -> float:
        """Calculate percentage change between two values."""
        if old_value == 0:
            return 100.0 if new_value > 0 else 0.0

        return ((new_value - old_value) / old_value) * 100
