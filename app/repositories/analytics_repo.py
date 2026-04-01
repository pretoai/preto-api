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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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

    async def get_all_time_request_count(self, workspace_id: int) -> int:
        """Get total request count across all time (no date filter)."""
        query = """
        SELECT count() as total_requests
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
        """
        result = execute_query(query, {"workspace_id": workspace_id})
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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
            toDate(timestamp) AS date,
            sum(total_cost_cents) as cost_cents,
            count() as request_count
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
        GROUP BY toDate(timestamp)
        ORDER BY toDate(timestamp)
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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

    async def get_usage_by_provider(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get cost/request breakdown grouped by provider."""
        query = """
        SELECT
            provider,
            sum(total_cost_cents) as cost_cents,
            count() as request_count,
            sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
        GROUP BY provider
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
                "provider": row[0],
                "cost_cents": row[1],
                "request_count": row[2],
                "total_tokens": row[3],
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
            toDate(timestamp) AS date,
            provider,
            model,
            sum(total_cost_cents) as cost_cents,
            count() as request_count,
            sum(total_tokens) as total_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
        GROUP BY toDate(timestamp), provider, model
        ORDER BY toDate(timestamp), cost_cents DESC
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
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

    # Agent Run Queries (Phase 2 ICP)

    async def get_agent_runs(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        feature_tag: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        """Get paginated list of agent runs from agent_run_summary MV."""
        feature_filter = ""
        params: dict[str, Any] = {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
            "offset": (page - 1) * page_size,
            "limit": page_size,
        }
        if feature_tag:
            feature_filter = "AND feature_tag = {feature_tag:String}"
            params["feature_tag"] = feature_tag

        count_query = f"""
        SELECT count(DISTINCT agent_run_id) as total
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND agent_run_id IS NOT NULL AND agent_run_id != ''
          {feature_filter.replace('feature_tag', 'feature')}
        """
        count_result = execute_query(count_query, params)
        total = count_result.first_row[0] if count_result.row_count > 0 else 0

        query = f"""
        SELECT
            agent_run_id,
            min(timestamp) as started_at,
            max(timestamp) as ended_at,
            count() as request_count,
            sum(total_cost_cents) as total_cost_cents,
            sum(prompt_tokens) as total_prompt_tokens,
            sum(completion_tokens) as total_completion_tokens,
            groupUniqArray(model) as models_used,
            groupUniqArray(provider) as providers_used,
            any(feature) as feature_tag
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND agent_run_id IS NOT NULL AND agent_run_id != ''
          {feature_filter.replace('feature_tag', 'feature')}
        GROUP BY agent_run_id
        ORDER BY started_at DESC
        LIMIT {{limit:UInt32}} OFFSET {{offset:UInt32}}
        """

        result = execute_query(query, params)

        runs = []
        for row in result.result_rows:
            started = row[1]
            ended = row[2]
            duration_ms = int((ended - started).total_seconds() * 1000) if started and ended else 0
            runs.append({
                "agent_run_id": row[0],
                "workspace_id": workspace_id,
                "started_at": str(started),
                "ended_at": str(ended),
                "request_count": row[3],
                "total_cost_cents": row[4],
                "total_prompt_tokens": row[5],
                "total_completion_tokens": row[6],
                "models_used": list(row[7]) if row[7] else [],
                "providers_used": list(row[8]) if row[8] else [],
                "feature_tag": row[9] if row[9] else None,
                "duration_ms": duration_ms,
            })

        return runs, total

    async def get_agent_run_detail(
        self,
        workspace_id: int,
        agent_run_id: str,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Get detailed view of a single agent run with individual requests."""
        # Summary
        summary_query = """
        SELECT
            min(timestamp) as started_at,
            max(timestamp) as ended_at,
            count() as request_count,
            sum(total_cost_cents) as total_cost_cents,
            sum(prompt_tokens) as total_prompt_tokens,
            sum(completion_tokens) as total_completion_tokens,
            groupUniqArray(model) as models_used,
            groupUniqArray(provider) as providers_used,
            any(feature) as feature_tag
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND agent_run_id = {agent_run_id:String}
        """
        params = {"workspace_id": workspace_id, "agent_run_id": agent_run_id}
        summary_result = execute_query(summary_query, params)

        row = summary_result.first_row
        started = row[0]
        ended = row[1]
        duration_ms = int((ended - started).total_seconds() * 1000) if started and ended else 0
        summary = {
            "agent_run_id": agent_run_id,
            "workspace_id": workspace_id,
            "started_at": str(started),
            "ended_at": str(ended),
            "request_count": row[2],
            "total_cost_cents": row[3],
            "total_prompt_tokens": row[4],
            "total_completion_tokens": row[5],
            "models_used": list(row[6]) if row[6] else [],
            "providers_used": list(row[7]) if row[7] else [],
            "feature_tag": row[8] if row[8] else None,
            "duration_ms": duration_ms,
        }

        # Individual requests
        requests_query = """
        SELECT
            request_id, timestamp, provider, model, feature,
            prompt_tokens, completion_tokens, total_cost_cents,
            latency_ms, status, context_utilization_pct
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND agent_run_id = {agent_run_id:String}
        ORDER BY timestamp ASC
        """
        requests_result = execute_query(requests_query, params)

        requests = [
            {
                "request_id": r[0],
                "timestamp": str(r[1]),
                "provider": r[2],
                "model": r[3],
                "feature": r[4],
                "prompt_tokens": r[5],
                "completion_tokens": r[6],
                "total_cost_cents": r[7],
                "latency_ms": r[8],
                "status": r[9],
                "context_utilization_pct": r[10],
            }
            for r in requests_result.result_rows
        ]

        return summary, requests

    async def get_agent_run_stats(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        feature_tag: str | None = None,
    ) -> dict[str, Any]:
        """Get aggregate statistics for agent runs."""
        feature_filter = ""
        params: dict[str, Any] = {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
        }
        if feature_tag:
            feature_filter = "AND feature = {feature_tag:String}"
            params["feature_tag"] = feature_tag

        query = f"""
        SELECT
            count() as total_runs,
            avg(run_cost) as avg_cost,
            median(run_cost) as median_cost,
            quantile(0.95)(run_cost) as p95_cost,
            avg(run_requests) as avg_requests,
            sum(run_cost) as total_cost
        FROM (
            SELECT
                agent_run_id,
                sum(total_cost_cents) as run_cost,
                count() as run_requests
            FROM llm_requests
            WHERE workspace_id = {{workspace_id:UInt32}}
              AND toDate(timestamp) >= {{start_date:Date}}
              AND toDate(timestamp) <= {{end_date:Date}}
              AND agent_run_id IS NOT NULL AND agent_run_id != ''
              {feature_filter}
            GROUP BY agent_run_id
        )
        """
        result = execute_query(query, params)

        if result.row_count == 0:
            return {
                "total_runs": 0,
                "avg_cost_cents": 0.0,
                "median_cost_cents": 0.0,
                "p95_cost_cents": 0.0,
                "avg_requests_per_run": 0.0,
                "total_cost_cents": 0,
            }

        row = result.first_row
        return {
            "total_runs": row[0],
            "avg_cost_cents": float(row[1]) if row[1] else 0.0,
            "median_cost_cents": float(row[2]) if row[2] else 0.0,
            "p95_cost_cents": float(row[3]) if row[3] else 0.0,
            "avg_requests_per_run": float(row[4]) if row[4] else 0.0,
            "total_cost_cents": int(row[5]) if row[5] else 0,
        }

    async def get_tts_breakdown(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Get TTS usage breakdown by provider, model, and voice_id."""
        query = """
        SELECT
            provider,
            model,
            voice_id,
            sum(input_characters)                       AS total_chars,
            count()                                     AS request_count,
            sum(total_cost_cents)                       AS total_cost_cents,
            round(sum(input_characters) / 150, 0)       AS estimated_audio_seconds
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND input_characters > 0
        GROUP BY provider, model, voice_id
        ORDER BY total_cost_cents DESC
        """
        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )
        rows = []
        for row in result.result_rows:
            provider, model, voice_id, total_chars, request_count, total_cost_cents, estimated_audio_seconds = row
            rows.append({
                "provider": provider,
                "model": model,
                "voice_id": voice_id or "",
                "total_chars": int(total_chars),
                "request_count": int(request_count),
                "total_cost_cents": int(total_cost_cents),
                "estimated_audio_seconds": int(estimated_audio_seconds),
            })
        return rows
