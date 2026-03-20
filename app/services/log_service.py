"""Log service for request logs with privacy controls."""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clickhouse import get_clickhouse_client
from app.models.workspace import Workspace


class LogService:
    """Service for request log operations with privacy enforcement."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db

    async def get_request_logs(
        self,
        workspace: Workspace,
        start_date: datetime,
        end_date: datetime,
        limit: int = 100,
        offset: int = 0,
        model: str | None = None,
        feature: str | None = None,
        end_user_id: str | None = None,
        environment: str | None = None,
        search: str | None = None,
        min_cost_cents: int | None = None,
        max_cost_cents: int | None = None,
        status_code: int | None = None,
    ) -> tuple[list[dict], int]:
        """
        Get request logs with filters and privacy enforcement.

        If workspace.log_prompts_and_completions is False, prompts and completions
        will be returned as "[Privacy: Disabled]".

        Args:
            workspace: Workspace object
            start_date: Start date
            end_date: End date
            limit: Max results
            offset: Pagination offset
            model: Filter by model
            feature: Filter by feature
            end_user_id: Filter by end user
            environment: Filter by environment
            search: Search in metadata
            min_cost_cents: Min cost filter
            max_cost_cents: Max cost filter
            status_code: Filter by status code

        Returns:
            Tuple of (logs list, total count)
        """
        ch_client = get_clickhouse_client()

        # Build WHERE clause
        where_clauses = [
            "workspace_id = {workspace_id:UInt32}",
            "toDate(timestamp) >= {start_date:Date}",
            "toDate(timestamp) <= {end_date:Date}",
        ]
        params = {
            "workspace_id": workspace.id,
            "start_date": start_date.date() if hasattr(start_date, 'date') else start_date,
            "end_date": end_date.date() if hasattr(end_date, 'date') else end_date,
        }

        if model:
            where_clauses.append("model = {model:String}")
            params["model"] = model

        if feature:
            where_clauses.append("feature = {feature:String}")
            params["feature"] = feature

        if end_user_id:
            where_clauses.append("end_user_id = {end_user_id:String}")
            params["end_user_id"] = end_user_id

        if environment:
            where_clauses.append("environment = {environment:String}")
            params["environment"] = environment

        if search:
            # Search in error_message since metadata column doesn't exist
            where_clauses.append("error_message LIKE {search:String}")
            params["search"] = f"%{search}%"

        if min_cost_cents is not None:
            where_clauses.append("total_cost_cents >= {min_cost:UInt32}")
            params["min_cost"] = min_cost_cents

        if max_cost_cents is not None:
            where_clauses.append("total_cost_cents <= {max_cost:UInt32}")
            params["max_cost"] = max_cost_cents

        if status_code is not None and status_code != 0:
            where_clauses.append("status = {status_code:UInt16}")
            params["status_code"] = status_code

        where_clause = " AND ".join(where_clauses)

        # Get total count
        count_query = f"""
        SELECT COUNT(*) as total
        FROM llm_requests
        WHERE {where_clause}
        """
        count_result = ch_client.query(count_query, parameters=params)
        total_count = count_result.first_row[0] if count_result.row_count > 0 else 0

        # Get logs
        query = f"""
        SELECT
            request_id,
            timestamp,
            model,
            feature,
            end_user_id,
            '' as prompt,
            '' as completion,
            prompt_tokens,
            completion_tokens,
            total_tokens,
            total_cost_cents,
            status,
            latency_ms,
            '' as metadata,
            model_requested,
            model_routed,
            routing_applied,
            routing_reason,
            routing_confidence
        FROM llm_requests
        WHERE {where_clause}
        ORDER BY timestamp DESC
        LIMIT {{limit:UInt32}}
        OFFSET {{offset:UInt32}}
        """
        params["limit"] = limit
        params["offset"] = offset

        result = ch_client.query(query, parameters=params)

        # Format results with privacy enforcement
        logs = []
        for row in result.result_rows:
            (
                request_id,
                timestamp,
                model,
                feature,
                end_user_id,
                prompt,
                completion,
                prompt_tokens,
                completion_tokens,
                total_tokens,
                total_cost_cents,
                status,
                latency_ms,
                metadata,
                model_requested,
                model_routed,
                routing_applied,
                routing_reason,
                routing_confidence,
            ) = row

            # Privacy enforcement (Gap #3 - respect log_prompts_and_completions setting)
            if not workspace.log_prompts_and_completions:
                prompt = "[Privacy: Disabled]"
                completion = "[Privacy: Disabled]"

            logs.append(
                {
                    "request_id": request_id,
                    "timestamp": timestamp.isoformat() if timestamp else None,
                    "model": model,
                    "feature": feature,
                    "end_user_id": end_user_id,
                    "prompt": prompt,
                    "completion": completion,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                    "total_cost_cents": total_cost_cents,
                    "status_code": status,
                    "latency_ms": latency_ms,
                    "metadata": metadata,
                    "model_requested": model_requested or None,
                    "model_routed": model_routed or None,
                    "routing_applied": bool(routing_applied),
                    "routing_reason": routing_reason or None,
                    "routing_confidence": float(routing_confidence) if routing_confidence else None,
                }
            )

        return logs, total_count

    async def get_request_log_detail(
        self,
        workspace: Workspace,
        request_id: str,
    ) -> dict | None:
        """
        Get detailed request log by ID with privacy enforcement.

        Args:
            workspace: Workspace object
            request_id: Request ID

        Returns:
            Log detail dict or None if not found
        """
        ch_client = get_clickhouse_client()

        query = """
        SELECT
            request_id,
            timestamp,
            model,
            feature,
            end_user_id,
            '' as prompt,
            '' as completion,
            prompt_tokens,
            completion_tokens,
            total_tokens,
            total_cost_cents,
            status,
            latency_ms,
            '' as metadata,
            provider,
            '' as provider_request_id,
            model_requested,
            model_routed,
            routing_applied,
            routing_reason,
            routing_confidence
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND request_id = {request_id:String}
        LIMIT 1
        """
        result = ch_client.query(
            query,
            parameters={
                "workspace_id": workspace.id,
                "request_id": request_id,
            },
        )

        if result.row_count == 0:
            return None

        row = result.first_row
        (
            request_id,
            timestamp,
            model,
            feature,
            end_user_id,
            prompt,
            completion,
            prompt_tokens,
            completion_tokens,
            total_tokens,
            total_cost_cents,
            status,
            latency_ms,
            metadata,
            provider,
            provider_request_id,
            model_requested,
            model_routed,
            routing_applied,
            routing_reason,
            routing_confidence,
        ) = row

        # Privacy enforcement
        if not workspace.log_prompts_and_completions:
            prompt = "[Privacy: Disabled]"
            completion = "[Privacy: Disabled]"

        return {
            "request_id": request_id,
            "timestamp": timestamp.isoformat() if timestamp else None,
            "model": model,
            "feature": feature,
            "end_user_id": end_user_id,
            "prompt": prompt,
            "completion": completion,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "total_cost_cents": total_cost_cents,
            "status_code": status,
            "latency_ms": latency_ms,
            "metadata": metadata,
            "provider": provider,
            "provider_request_id": provider_request_id,
            "model_requested": model_requested or None,
            "model_routed": model_routed or None,
            "routing_applied": bool(routing_applied),
            "routing_reason": routing_reason or None,
            "routing_confidence": float(routing_confidence) if routing_confidence else None,
        }

    async def export_request_logs(
        self,
        workspace: Workspace,
        start_date: datetime,
        end_date: datetime,
        format: str = "csv",
    ) -> str:
        """
        Export request logs to CSV/JSON with privacy enforcement.

        Args:
            workspace: Workspace object
            start_date: Start date
            end_date: End date
            format: Export format (csv or json)

        Returns:
            Export data as string
        """
        # Get all logs without limit
        logs, _ = await self.get_request_logs(
            workspace=workspace,
            start_date=start_date,
            end_date=end_date,
            limit=100000,  # Large limit for export
            offset=0,
        )

        if format == "csv":
            # CSV format
            import csv
            import io

            output = io.StringIO()
            if logs:
                writer = csv.DictWriter(output, fieldnames=logs[0].keys())
                writer.writeheader()
                writer.writerows(logs)

            return output.getvalue()
        else:
            # JSON format
            import json

            return json.dumps(logs, indent=2)
