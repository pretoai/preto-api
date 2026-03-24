"""Usage service with insight generation (Gap #13)."""

import csv
import io
from datetime import date
from typing import Any

from app.core.redis import get_cache, set_cache
from app.repositories.analytics_repo import AnalyticsRepository


class UsageService:
    """Service for usage data with insights generation (Gap #13)."""

    def __init__(self):
        """Initialize service."""
        self.analytics_repo = AnalyticsRepository()

    async def get_usage_by_model(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """
        Get usage breakdown by model with trend data.

        Returns trend chart data + summary table.
        """
        cache_key = f"usage:by_model:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Get trend data
        trend = await self.analytics_repo.get_usage_by_model_trend(
            workspace_id,
            start_date,
            end_date,
        )

        # Get summary table
        summary = await self.analytics_repo.get_cost_by_model(
            workspace_id,
            start_date,
            end_date,
        )

        result = {
            "trend": trend,
            "summary": summary,
        }

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    async def get_usage_by_provider(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """Get cost/request breakdown by provider (OpenAI, Anthropic, etc.)."""
        cache_key = f"usage:by_provider:{workspace_id}:{start_date}:{end_date}"

        cached = await get_cache(cache_key)
        if cached:
            return cached

        data = await self.analytics_repo.get_usage_by_provider(
            workspace_id,
            start_date,
            end_date,
        )

        result = {"breakdown": data}
        await set_cache(cache_key, result, ttl=600)
        return result

    async def get_usage_by_feature(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """Get usage breakdown by feature (chat, completion, embedding, etc.)."""
        cache_key = f"usage:by_feature:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        data = await self.analytics_repo.get_usage_by_feature(
            workspace_id,
            start_date,
            end_date,
        )

        result = {"breakdown": data}

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    async def get_usage_by_user(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """Get per end-user cost breakdown."""
        cache_key = f"usage:by_user:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        data = await self.analytics_repo.get_usage_by_end_user(
            workspace_id,
            start_date,
            end_date,
        )

        result = {"users": data}

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    async def get_usage_by_environment(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """Get usage breakdown by environment (production, staging, dev, etc.)."""
        cache_key = f"usage:by_environment:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        data = await self.analytics_repo.get_usage_by_environment(
            workspace_id,
            start_date,
            end_date,
        )

        result = {"breakdown": data}

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    async def get_usage_by_day(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """
        Get daily usage with spike indicators.

        Marks days that are >50% above 7-day average.
        """
        cache_key = f"usage:by_day:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        daily_data = await self.analytics_repo.get_cost_by_day(
            workspace_id,
            start_date,
            end_date,
        )

        # Calculate spike indicators (>50% above 7-day average)
        spike_threshold = 1.5  # 50% above average
        for i, day in enumerate(daily_data):
            # Calculate 7-day average (or available days)
            start_idx = max(0, i - 6)
            window = daily_data[start_idx : i + 1]
            avg_cost = sum(d["cost_cents"] for d in window) / len(window)

            # Mark as spike if >50% above average
            day["is_spike"] = day["cost_cents"] > (avg_cost * spike_threshold)

        result = {"daily_usage": daily_data}

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    async def get_usage_by_hour(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> dict[str, Any]:
        """
        Get hourly usage patterns with insights (Gap #13).

        Generates insights like:
        - "70% of usage occurs between 9 AM and 1 PM"
        - "Peak usage hour: 10 AM (25% of daily requests)"
        - "Lowest usage: 3 AM - 5 AM"
        """
        cache_key = f"usage:by_hour:{workspace_id}:{start_date}:{end_date}"

        # Check cache
        cached = await get_cache(cache_key)
        if cached:
            return cached

        # Query data
        hourly_data = await self.analytics_repo.get_usage_by_hour(
            workspace_id,
            start_date,
            end_date,
        )

        # Generate insights (Gap #13)
        insights = self._generate_hourly_insights(hourly_data)

        result = {
            "hourly_usage": hourly_data,
            "insights": insights,
        }

        # Cache for 10 minutes
        await set_cache(cache_key, result, ttl=600)

        return result

    def _generate_hourly_insights(self, hourly_data: list[dict[str, Any]]) -> list[str]:
        """
        Generate usage insights from hourly data (Gap #13).

        Returns list of human-readable insights.
        """
        if not hourly_data:
            return ["No data available for insights"]

        insights = []

        # Calculate total requests
        total_requests = sum(h["request_count"] for h in hourly_data)

        # Find peak hour
        peak_hour = max(hourly_data, key=lambda h: h["request_count"])
        peak_percentage = (peak_hour["request_count"] / total_requests) * 100
        insights.append(
            f"Peak usage hour: {peak_hour['hour']}:00 "
            f"({peak_percentage:.1f}% of requests)"
        )

        # Find clustering (consecutive hours with high usage)
        threshold = total_requests / len(hourly_data)  # Average per hour
        high_usage_hours = [h for h in hourly_data if h["request_count"] > threshold]

        if high_usage_hours:
            # Find consecutive clusters
            clusters = []
            current_cluster = [high_usage_hours[0]["hour"]]

            for i in range(1, len(high_usage_hours)):
                if high_usage_hours[i]["hour"] == high_usage_hours[i - 1]["hour"] + 1:
                    current_cluster.append(high_usage_hours[i]["hour"])
                else:
                    if len(current_cluster) >= 3:  # At least 3 consecutive hours
                        clusters.append(current_cluster)
                    current_cluster = [high_usage_hours[i]["hour"]]

            if len(current_cluster) >= 3:
                clusters.append(current_cluster)

            # Report largest cluster
            if clusters:
                largest_cluster = max(clusters, key=len)
                cluster_requests = sum(
                    h["request_count"]
                    for h in hourly_data
                    if h["hour"] in largest_cluster
                )
                cluster_percentage = (cluster_requests / total_requests) * 100
                insights.append(
                    f"{cluster_percentage:.0f}% of usage occurs between "
                    f"{largest_cluster[0]}:00 and {largest_cluster[-1]}:00"
                )

        # Find low usage period
        low_hour = min(hourly_data, key=lambda h: h["request_count"])
        if low_hour["request_count"] < threshold * 0.2:  # Less than 20% of average
            insights.append(f"Lowest usage: {low_hour['hour']}:00")

        return insights

    async def export_usage_csv(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        view: str = "by-model",
    ) -> str:
        """
        Export usage data as CSV.

        Args:
            workspace_id: Workspace ID
            start_date: Start date
            end_date: End date
            view: View type (by-model, by-feature, by-user, by-day, by-hour)

        Returns:
            CSV string
        """
        # Get data based on view
        if view == "by-model":
            data = (await self.get_usage_by_model(workspace_id, start_date, end_date))[
                "summary"
            ]
            fieldnames = ["provider", "model", "cost_cents", "request_count", "total_tokens"]

        elif view == "by-feature":
            data = (await self.get_usage_by_feature(workspace_id, start_date, end_date))[
                "breakdown"
            ]
            fieldnames = ["feature", "cost_cents", "request_count", "total_tokens"]

        elif view == "by-user":
            data = (await self.get_usage_by_user(workspace_id, start_date, end_date))["users"]
            fieldnames = ["end_user_id", "cost_cents", "request_count", "total_tokens"]

        elif view == "by-day":
            data = (await self.get_usage_by_day(workspace_id, start_date, end_date))[
                "daily_usage"
            ]
            fieldnames = ["date", "cost_cents", "request_count", "is_spike"]

        elif view == "by-hour":
            data = (await self.get_usage_by_hour(workspace_id, start_date, end_date))[
                "hourly_usage"
            ]
            fieldnames = ["hour", "request_count", "cost_cents", "avg_latency"]

        elif view == "by-provider":
            data = (await self.get_usage_by_provider(workspace_id, start_date, end_date))[
                "breakdown"
            ]
            fieldnames = ["provider", "cost_cents", "request_count", "total_tokens"]

        else:
            raise ValueError(f"Invalid view: {view}")

        # Generate CSV
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)

        return output.getvalue()
