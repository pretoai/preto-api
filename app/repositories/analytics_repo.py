"""Analytics repository for ClickHouse queries."""

from datetime import date
from typing import Any

from app.core.clickhouse import execute_query


class AnalyticsRepository:
    """Repository for analytics queries on ClickHouse."""

    def __init__(self):
        """Initialize repository."""
        pass

    # Dashboard Queries

    async def get_total_cost(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> int:
        """Get total cost in cents for date range."""
        query = """
        SELECT sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return result.first_row[0] if result.row_count > 0 else 0

    async def get_total_requests(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> int:
        """Get total request count for date range."""
        query = """
        SELECT count() as total_requests
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return result.first_row[0] if result.row_count > 0 else 0

    async def get_total_tokens(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> int:
        """Get total tokens for date range."""
        query = """
        SELECT sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return result.first_row[0] if result.row_count > 0 else 0

    async def get_average_latency(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> float:
        """Get average latency in ms for date range."""
        query = """
        SELECT if(isNaN(avg(latency_ms)), 0.0, avg(latency_ms)) as avg_latency
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return result.first_row[0] if result.row_count > 0 else 0.0

    async def get_cost_by_day(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get daily cost breakdown."""
        query = """
        SELECT
            date,
            sum(total_cost_cents) as cost_cents,
            count() as request_count
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        GROUP BY date
        ORDER BY date
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return [
            {
                "date": str(row[0]),
                "cost_cents": row[1],
                "request_count": row[2],
            }
            for row in result.result_rows
        ]

    async def get_cost_by_model(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get cost breakdown by model."""
        query = """
        SELECT
            provider,
            model,
            sum(total_cost_cents) as cost_cents,
            count() as request_count,
            sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        GROUP BY provider, model
        ORDER BY cost_cents DESC
        LIMIT 20
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return [
            {
                "provider": row[0],
                "model": row[1],
                "cost_cents": row[2],
                "request_count": row[3],
                "total_tokens": row[4],
            }
            for row in result.result_rows
        ]

    # Usage Explorer Queries (Gap #1)

    async def get_usage_by_model_trend(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get usage trend by model over time."""
        query = """
        SELECT
            date,
            provider,
            model,
            sum(total_cost_cents) as cost_cents,
            count() as request_count,
            sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        GROUP BY date, provider, model
        ORDER BY date, cost_cents DESC
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return [
            {
                "date": str(row[0]),
                "provider": row[1],
                "model": row[2],
                "cost_cents": row[3],
                "request_count": row[4],
                "total_tokens": row[5],
            }
            for row in result.result_rows
        ]

    async def get_usage_by_feature(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get usage breakdown by feature."""
        query = """
        SELECT
            feature,
            sum(total_cost_cents) as cost_cents,
            count() as request_count,
            sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        GROUP BY feature
        ORDER BY cost_cents DESC
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return [
            {
                "feature": row[0],
                "cost_cents": row[1],
                "request_count": row[2],
                "total_tokens": row[3],
            }
            for row in result.result_rows
        ]

    async def get_usage_by_end_user(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get usage breakdown by end user."""
        query = """
        SELECT
            end_user_id,
            sum(total_cost_cents) as cost_cents,
            count() as request_count,
            sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
          AND end_user_id != ''
        GROUP BY end_user_id
        ORDER BY cost_cents DESC
        LIMIT 100
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return [
            {
                "end_user_id": row[0],
                "cost_cents": row[1],
                "request_count": row[2],
                "total_tokens": row[3],
            }
            for row in result.result_rows
        ]

    async def get_usage_by_environment(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get usage breakdown by environment."""
        query = """
        SELECT
            environment,
            sum(total_cost_cents) as cost_cents,
            count() as request_count,
            sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
          AND environment != ''
        GROUP BY environment
        ORDER BY cost_cents DESC
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return [
            {
                "environment": row[0],
                "cost_cents": row[1],
                "request_count": row[2],
                "total_tokens": row[3],
            }
            for row in result.result_rows
        ]

    async def get_usage_by_hour(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get hourly usage patterns (for insights - Gap #13)."""
        query = """
        SELECT
            toHour(timestamp) as hour,
            count() as request_count,
            sum(total_cost_cents) as cost_cents,
            if(isNaN(avg(latency_ms)), 0.0, avg(latency_ms)) as avg_latency
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        GROUP BY hour
        ORDER BY hour
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        return [
            {
                "hour": row[0],
                "request_count": row[1],
                "cost_cents": row[2],
                "avg_latency": row[3],
            }
            for row in result.result_rows
        ]

    async def get_recent_requests(
        self,
        workspace_id: int,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Get most recent requests for activity feed."""
        query = """
        SELECT
            request_id,
            timestamp,
            provider,
            model,
            feature,
            total_cost_cents,
            total_tokens,
            status
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
        ORDER BY timestamp DESC
        LIMIT {limit:UInt32}
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "limit": limit,
            },
        )

        return [
            {
                "request_id": row[0],
                "timestamp": str(row[1]),
                "provider": row[2],
                "model": row[3],
                "feature": row[4],
                "cost_cents": row[5],
                "total_tokens": row[6],
                "status": row[7],
            }
            for row in result.result_rows
        ]
