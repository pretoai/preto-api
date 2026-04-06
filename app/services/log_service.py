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
            routing_confidence,
            thinking_tokens,
            CASE WHEN ts_auth_completed_ms > 0 THEN true ELSE false END AS has_trace_data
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
                thinking_tokens,
                has_trace_data,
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
                    "thinking_tokens": int(thinking_tokens) if thinking_tokens else 0,
                    "has_trace_data": bool(has_trace_data),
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
            routing_confidence,
            thinking_tokens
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
            thinking_tokens,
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
            "thinking_tokens": int(thinking_tokens) if thinking_tokens else 0,
        }

    async def get_request_trace(
        self,
        workspace,
        request_id: str,
        include_original_prompt: bool = False,
    ) -> dict | None:
        """
        Build the full 5-stage request trace for a single request.

        Reads all trace columns from llm_requests and llm_prompts, then
        reconstructs the pipeline timeline from per-stage timestamps.
        Returns None if the request is not found or has no trace data.

        Args:
            workspace: Workspace object (for privacy enforcement)
            request_id: Request UUID string
            include_original_prompt: If True, decrypt and include original prompt
                before PII masking (caller must have verified Owner role).
        """
        from app.core.security import decrypt_api_key

        ch_client = get_clickhouse_client()

        # ── Main request row ──────────────────────────────────────────────────
        row_result = ch_client.query(
            """
            SELECT
                request_id,
                timestamp,
                provider,
                model,
                model_requested,
                model_routed,
                feature,
                end_user_id,
                environment,
                status,
                latency_ms,
                prompt_tokens,
                completion_tokens,
                total_tokens,
                total_cost_cents,
                error_message,
                is_streaming,
                pii_detected_count,
                pii_entities_detected,
                pii_entities_masked,
                pii_entity_count,
                document_type,
                document_ocr_performed,
                ts_auth_completed_ms,
                ts_pii_masking_started_ms,
                ts_pii_masking_completed_ms,
                ts_upstream_sent_ms,
                ts_upstream_received_ms,
                ts_response_forwarded_ms,
                request_headers_json,
                response_headers_json,
                prompt_content_original_encrypted
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND request_id   = {request_id:String}
            LIMIT 1
            """,
            parameters={"workspace_id": workspace.id, "request_id": request_id},
        )

        if row_result.row_count == 0:
            return None

        r = row_result.first_row
        (
            req_id, timestamp, provider, model, model_requested, model_routed,
            feature, end_user_id, environment, http_status, latency_ms,
            prompt_tokens, completion_tokens, total_tokens, total_cost_cents,
            error_message, is_streaming,
            pii_detected_count, pii_entities_detected, pii_entities_masked, pii_entity_count,
            document_type, document_ocr_performed,
            ts_auth_ms, ts_pii_start_ms, ts_pii_end_ms,
            ts_up_sent_ms, ts_up_recv_ms, ts_resp_fwd_ms,
            req_headers_json, resp_headers_json,
            prompt_encrypted,
        ) = r

        # Guard: only return trace data if timestamps are present (migration deployed)
        if ts_auth_ms == 0.0 and ts_up_sent_ms == 0.0:
            return None

        # ── Prompt / completion from llm_prompts ──────────────────────────────
        prompt_text = ""
        completion_text = ""
        if workspace.log_prompts_and_completions:
            pr = ch_client.query(
                """
                SELECT prompt, completion
                FROM llm_prompts
                WHERE workspace_id = {workspace_id:UInt32}
                  AND request_id   = {request_id:String}
                LIMIT 1
                """,
                parameters={"workspace_id": workspace.id, "request_id": request_id},
            )
            if pr.row_count > 0:
                prompt_text, completion_text = pr.first_row

        # ── PII entities from pii_masking_audit (if available) ────────────────
        pii_entities_detail: list[dict] = []
        try:
            ea = ch_client.query(
                """
                SELECT entity_type, masking_action, masking_strategy, confidence_score,
                       entity_value_masked, rule_level
                FROM pii_masking_audit
                WHERE workspace_id    = {workspace_id:UInt32}
                  AND preto_request_id = {request_id:String}
                ORDER BY confidence_score DESC
                """,
                parameters={"workspace_id": workspace.id, "request_id": request_id},
            )
            for er in ea.result_rows:
                pii_entities_detail.append({
                    "type": er[0],
                    "action": er[1],
                    "strategy": er[2] or None,
                    "confidence": float(er[3]),
                    "masked_value": er[4] or None,
                    "rule_level": er[5],
                })
        except Exception:
            pass  # pii_masking_audit may not exist in all deployments

        # ── Parse header JSON strings ─────────────────────────────────────────
        import json as _json

        def _parse_headers(raw: str | None) -> dict:
            if not raw:
                return {}
            try:
                return _json.loads(raw)
            except Exception:
                return {}

        req_headers = _parse_headers(req_headers_json)
        resp_headers = _parse_headers(resp_headers_json)

        # ── Decrypt original prompt (owner-only) ──────────────────────────────
        original_prompt: str | None = None
        if include_original_prompt and prompt_encrypted:
            try:
                original_prompt = decrypt_api_key(prompt_encrypted)
            except Exception:
                original_prompt = None

        # ── Build pipeline stages ─────────────────────────────────────────────
        total_ms = float(latency_ms)

        stages: list[dict] = []

        # Stage 1: Request Received (always present)
        stages.append({
            "name": "request_received",
            "display_name": "Request Received",
            "status": "completed",
            "started_at_ms": 0.0,
            "completed_at_ms": 0.0,
            "duration_ms": 0.0,
            "details": {
                "headers": req_headers,
                "feature": feature or None,
                "end_user_id": end_user_id or None,
                "environment": environment or None,
                "document_type": document_type or None,
                "is_streaming": bool(is_streaming),
            },
        })

        # Stage 2: Auth & Guardrails
        stages.append({
            "name": "auth_and_guardrails",
            "display_name": "Authentication & Guardrails",
            "status": "completed",
            "started_at_ms": 0.0,
            "completed_at_ms": ts_auth_ms,
            "duration_ms": ts_auth_ms,
            "details": {
                "guardrails": {
                    "pii": pii_detected_count > 0 or ts_pii_start_ms > 0,
                },
            },
        })

        # Stage 3: PII Masking (only when active)
        pii_mode = None
        if ts_pii_start_ms > 0:
            pii_masked_count = len(pii_entities_masked) if pii_entities_masked else 0
            pii_mode = "enforce" if pii_masked_count > 0 else "observe"
            stages.append({
                "name": "pii_masking",
                "display_name": "PII Masking",
                "status": "completed",
                "started_at_ms": ts_pii_start_ms,
                "completed_at_ms": ts_pii_end_ms,
                "duration_ms": ts_pii_end_ms - ts_pii_start_ms,
                "details": {
                    "mode": pii_mode,
                    "document_type": document_type or None,
                    "entities_detected": pii_detected_count,
                    "entities_masked": pii_masked_count,
                    "entities": pii_entities_detail,
                    "prompt_masked": prompt_text if workspace.log_prompts_and_completions else None,
                    "prompt_original": original_prompt,
                    "ocr_performed": bool(document_ocr_performed),
                },
            })

        # Stage 4: Sent to Provider
        provider_duration = ts_up_recv_ms - ts_up_sent_ms if ts_up_recv_ms > ts_up_sent_ms else 0.0
        stages.append({
            "name": "provider_request",
            "display_name": "Sent to Provider",
            "status": "completed" if http_status < 500 else "error",
            "started_at_ms": ts_up_sent_ms,
            "completed_at_ms": ts_up_recv_ms,
            "duration_ms": provider_duration,
            "details": {
                "provider": provider or None,
                "model_requested": model_requested or model,
                "model_returned": model_routed or model,
                "streaming": bool(is_streaming),
                "http_status": int(http_status),
                "input_tokens": int(prompt_tokens),
                "output_tokens": int(completion_tokens),
                "total_tokens": int(total_tokens),
                "error_message": error_message or None,
            },
        })

        # Stage 5: Response Returned
        resp_duration = ts_resp_fwd_ms - ts_up_recv_ms if ts_resp_fwd_ms > ts_up_recv_ms else 0.0
        stages.append({
            "name": "response_returned",
            "display_name": "Response Returned",
            "status": "completed" if http_status < 400 else "error",
            "started_at_ms": ts_up_recv_ms,
            "completed_at_ms": ts_resp_fwd_ms,
            "duration_ms": resp_duration,
            "details": {
                "http_status_returned": int(http_status),
                "cost_usd": (total_cost_cents or 0) / 100.0,
                "response_headers": resp_headers,
                "completion_content": completion_text if workspace.log_prompts_and_completions else None,
            },
        })

        # ── Latency breakdown ─────────────────────────────────────────────────
        pii_ms = (ts_pii_end_ms - ts_pii_start_ms) if ts_pii_start_ms > 0 else 0.0
        overhead_ms = total_ms - provider_duration
        overhead_pct = round((overhead_ms / total_ms * 100) if total_ms > 0 else 0.0, 1)

        return {
            "request_id": str(req_id),
            "timestamp": timestamp.isoformat() if timestamp else None,
            "total_latency_ms": total_ms,
            "pipeline": {"stages": stages},
            "summary": {
                "provider": provider or None,
                "model": model or None,
                "status": "success" if http_status < 400 else "error",
                "cost_usd": (total_cost_cents or 0) / 100.0,
                "input_tokens": int(prompt_tokens),
                "output_tokens": int(completion_tokens),
                "pii_detected": pii_detected_count > 0,
                "pii_entities_count": int(pii_detected_count),
                "pii_entities_masked": len(pii_entities_masked) if pii_entities_masked else 0,
                "feature_tag": feature or None,
                "document_type": document_type or None,
                "environment": environment or None,
            },
            "latency_breakdown": {
                "auth_ms": ts_auth_ms,
                "pii_masking_ms": pii_ms,
                "provider_ms": provider_duration,
                "response_forwarding_ms": resp_duration,
                "total_ms": total_ms,
                "preto_overhead_ms": overhead_ms,
                "preto_overhead_pct": overhead_pct,
            },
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
