"""Telemetry ingest service — processes daemon-originated LLM telemetry events.

All daemon telemetry flows into the existing llm_requests ClickHouse table with
source='daemon'. Cost is always recalculated server-side from the pricing registry
— daemon-reported costs are ignored to prevent inflated or stale figures.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clickhouse import execute_command
from app.models.workspace import Workspace
from app.schemas.telemetry import IngestResponse, SessionSummary, TelemetryBatch, TelemetryEvent
from app.services.developer_profile_service import DeveloperProfileService
from app.services.pricing_service import PricingService

logger = logging.getLogger(__name__)


class TelemetryIngestService:
    """Ingests batches of telemetry events from the preto daemon into ClickHouse."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.pricing = PricingService(db)
        self.profile_svc = DeveloperProfileService(db)

    async def ingest_batch(
        self,
        workspace: Workspace,
        batch: TelemetryBatch,
    ) -> IngestResponse:
        """Process a TelemetryBatch, writing rows into llm_requests.

        Steps:
          1. For each event, look up model pricing and calculate cost server-side.
          2. Respect workspace-level privacy settings (null out prompt/completion
             content if privacy_send_prompts=False).
          3. Bulk-insert all valid rows into ClickHouse.
          4. Return accepted/rejected counts with per-event error details.
        """
        # Look up the developer profile to check privacy settings.
        # workspace.id is an int; find the first member's user_id to check profile.
        # For daemon auth we don't have a user_id — use workspace-level privacy as fallback.
        # Privacy check: if the workspace has log_prompts=False, mask prompt content.
        mask_prompts = not (workspace.log_prompts if hasattr(workspace, "log_prompts") else False)

        accepted = 0
        rejected = 0
        errors: list[str] = []

        rows: list[dict] = []

        for event in batch.events:
            try:
                row = await self._build_row(
                    workspace_id=workspace.id,
                    event=event,
                    tool_name=batch.tool_name,
                    daemon_version=batch.daemon_version,
                    mask_prompts=mask_prompts,
                )
                rows.append(row)
            except Exception as exc:
                rejected += 1
                errors.append(f"event_id={event.event_id}: {exc}")
                logger.warning("Failed to build row for event %s: %s", event.event_id, exc)

        if rows:
            try:
                await self._insert_rows(rows)
                accepted = len(rows)
                # Track last event + daily count for the health endpoint
                await self._track_ingest_in_redis(workspace.id, accepted)
            except Exception as exc:
                # On bulk insert failure, mark all as rejected
                rejected += len(rows)
                errors.append(f"ClickHouse insert failed: {exc}")
                logger.error("ClickHouse bulk insert failed: %s", exc)
                accepted = 0

        # Process session summaries (upsert projects; return count)
        accepted_summaries = 0
        if batch.session_summaries:
            try:
                await self._upsert_projects(workspace.id, batch.session_summaries)
                accepted_summaries = len(batch.session_summaries)
            except Exception as exc:
                logger.warning("Session summary upsert failed: %s", exc)

        return IngestResponse(
            accepted=accepted,
            rejected=rejected,
            accepted_summaries=accepted_summaries,
            errors=errors,
        )

    async def _build_row(
        self,
        workspace_id: int,
        event: TelemetryEvent,
        tool_name: str,
        daemon_version: str,
        mask_prompts: bool,
    ) -> dict:
        """Transform a TelemetryEvent into a dict ready for ClickHouse insertion."""
        # Server-side cost calculation — never use daemon-reported costs
        total_cost_cents = 0
        prompt_cost_cents = 0
        completion_cost_cents = 0

        if event.model and event.provider:
            cost_result = await self.pricing.calculate_cost(
                provider=event.provider,
                model=event.model,
                prompt_tokens=event.input_tokens,
                completion_tokens=event.output_tokens,
            )
            if cost_result is not None:
                prompt_cost_cents, completion_cost_cents, total_cost_cents = cost_result
                # Add cache token costs using Anthropic pricing multipliers:
                # cache_read  = 10% of input rate (90% discount)
                # cache_write = 125% of input rate (25% premium)
                if event.input_tokens > 0 and prompt_cost_cents > 0:
                    per_input_token_cents = prompt_cost_cents / event.input_tokens
                    cache_read_cost = int(event.cache_read_tokens * per_input_token_cents * 0.1)
                    cache_write_cost = int(event.cache_write_tokens * per_input_token_cents * 1.25)
                    total_cost_cents += cache_read_cost + cache_write_cost

        # Privacy: null out content if masked
        prompt_content = None
        completion_content = None
        if not mask_prompts:
            prompt_content = event.prompt_content
            completion_content = event.completion_content

        # Generate a request_id for ClickHouse deduplication
        request_id = event.event_id or str(uuid.uuid4())

        return {
            "request_id": request_id,
            "workspace_id": workspace_id,
            "api_key_id": 0,  # daemon events have no api_key_id
            "timestamp": event.timestamp,
            "provider": event.provider or "",
            "model": event.model or "",
            "feature": "",
            "end_user_id": "",
            "environment": "local",
            "prompt_tokens": event.input_tokens,
            "completion_tokens": event.output_tokens,
            "total_tokens": event.input_tokens + event.output_tokens,
            "prompt_cost_cents": prompt_cost_cents,
            "completion_cost_cents": completion_cost_cents,
            "total_cost_cents": total_cost_cents,
            "status": 200,
            "latency_ms": 0,
            "ttfb_ms": 0,
            "is_streaming": False,
            "error_message": "",
            "prompt_hash": "",
            "cache_hit": False,
            # New developer columns
            "source": "daemon",
            "tool_name": tool_name,
            "session_id": event.session_id or "",
            "session_turn_number": event.turn_number,
            "session_total_turns": 0,  # set when session ends
            "context_tokens_at_turn": event.context_tokens_at_turn,
            "cache_read_tokens": event.cache_read_tokens,
            "cache_write_tokens": event.cache_write_tokens,
            "files_read": event.files_read,
            "files_written": event.files_written,
            "commands_run": event.commands_run,
            "plan_type": event.plan_type or "",
            "billing_mode": event.billing_mode or "",
            # Developer telemetry columns (migration 016)
            "context_window_pct": event.context_window_pct,
            "tool_calls_count": event.tool_calls_count,
            "git_branch": event.git_branch or "",
            "project_hash": event.project_path_hash or event.project_hash or "",
        }

    async def _track_ingest_in_redis(self, workspace_id: int, event_count: int) -> None:
        """Update Redis keys used by the /telemetry/health endpoint."""
        try:
            from app.core.redis import get_redis

            redis = await get_redis()
            now_iso = datetime.now(timezone.utc).isoformat()
            seconds_to_midnight = 86400 - (int(time.time()) % 86400)
            pipe = redis.pipeline()
            pipe.set(f"daemon:{workspace_id}:last_event", now_iso, ex=86400)
            pipe.incrby(f"daemon:{workspace_id}:events_today", event_count)
            pipe.expire(f"daemon:{workspace_id}:events_today", seconds_to_midnight)
            await pipe.execute()
        except Exception as exc:
            logger.warning("Redis tracking failed (non-blocking): %s", exc)

    async def _upsert_projects(
        self, workspace_id: int, summaries: list[SessionSummary]
    ) -> None:
        """Upsert developer_projects rows from session summaries.

        Wired to DeveloperProject model — created in Gap 8.
        No-ops gracefully if the table does not yet exist.
        """
        try:
            from app.models.developer_project import DeveloperProject
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            for s in summaries:
                if not s.project_hash:
                    continue
                stmt = (
                    pg_insert(DeveloperProject)
                    .values(
                        workspace_id=workspace_id,
                        project_hash=s.project_hash,
                        display_name=s.project_name or s.project_hash[:12],
                        tool_name=s.tool_name,
                        last_seen_at=s.ended_at,
                    )
                    .on_conflict_do_update(
                        index_elements=["workspace_id", "project_hash"],
                        set_={
                            "last_seen_at": s.ended_at,
                            "session_count": DeveloperProject.session_count + 1,
                            "total_tokens": (
                                DeveloperProject.total_tokens
                                + s.total_input_tokens
                                + s.total_output_tokens
                            ),
                        },
                    )
                )
                await self.db.execute(stmt)
            await self.db.commit()
        except ImportError:
            # DeveloperProject model not yet migrated — skip silently
            pass
        except Exception as exc:
            logger.warning("developer_projects upsert failed: %s", exc)

    async def _insert_rows(self, rows: list[dict]) -> None:
        """Bulk-insert rows into ClickHouse llm_requests."""
        if not rows:
            return

        columns = list(rows[0].keys())
        col_list = ", ".join(columns)

        def _fmt(v: object) -> str:
            if v is None:
                return "NULL"
            if isinstance(v, bool):
                return "1" if v else "0"
            if isinstance(v, (int, float)):
                return str(v)
            if isinstance(v, datetime):
                ts = v.replace(tzinfo=None) if v.tzinfo else v
                return f"'{ts.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}'"
            if isinstance(v, list):
                escaped = [f"'{str(s).replace(chr(39), chr(39)+chr(39))}'" for s in v]
                return f"[{', '.join(escaped)}]"
            safe = str(v).replace("'", "''")
            return f"'{safe}'"

        value_rows = []
        for row in rows:
            vals = ", ".join(_fmt(row[col]) for col in columns)
            value_rows.append(f"({vals})")

        sql = f"INSERT INTO llm_requests ({col_list}) VALUES {', '.join(value_rows)}"
        execute_command(sql)
