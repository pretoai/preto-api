"""Telemetry ingestion endpoints for the preto daemon.

POST /api/v1/telemetry/ingest   — batch of LLM telemetry events
POST /api/v1/telemetry/heartbeat — daemon liveness ping
GET  /api/v1/telemetry/health   — public health-check (no auth)

Auth: daemon API key via `Authorization: Bearer pk_live_*`
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_daemon_workspace, get_db
from app.core.clickhouse import execute_query
from app.core.redis import get_redis
from app.models.workspace import Workspace
from app.schemas.telemetry import (
    HeartbeatRequest,
    HeartbeatResponse,
    IngestResponse,
    TelemetryBatch,
    TelemetryHealthResponse,
)
from app.services.developer_profile_service import DeveloperProfileService
from app.services.telemetry_ingest_service import TelemetryIngestService

try:
    from app.core.constants import FEATURE_SESSION_END_RULES
except ImportError:
    FEATURE_SESSION_END_RULES = True

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/telemetry", tags=["telemetry"])

_RATE_LIMIT_EVENTS_PER_MINUTE = 1000


async def _check_ingest_rate_limit(workspace_id: int, event_count: int) -> None:
    """Sliding-window rate limit: 1000 events/min per workspace.

    Uses a Redis sorted set (score = timestamp) to implement a 60-second
    sliding window.  Raises HTTP 429 if the limit would be exceeded.
    """
    try:
        redis = await get_redis()
        key = f"rl:telemetry:ingest:{workspace_id}"
        now = time.time()
        window_start = now - 60.0

        pipe = redis.pipeline()
        pipe.zremrangebyscore(key, 0, window_start)
        pipe.zcard(key)
        pipe.expire(key, 120)
        _, current_count, _ = await pipe.execute()

        if current_count + event_count > _RATE_LIMIT_EVENTS_PER_MINUTE:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Rate limit exceeded: {_RATE_LIMIT_EVENTS_PER_MINUTE} events/min "
                    f"per workspace. Current window: {current_count} events."
                ),
                headers={"Retry-After": "60"},
            )

        # Record events as individual entries in the window
        pipe2 = redis.pipeline()
        for i in range(event_count):
            pipe2.zadd(key, {f"{now:.6f}:{i}": now})
        pipe2.expire(key, 120)
        await pipe2.execute()
    except HTTPException:
        raise
    except Exception as exc:
        # Redis failure must not block ingestion
        logger.warning("Rate limit check failed (non-blocking): %s", exc)


@router.get("/health", response_model=TelemetryHealthResponse, include_in_schema=True)
async def telemetry_health(
    workspace: Annotated[Workspace, Depends(get_daemon_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TelemetryHealthResponse:
    """Authenticated health-check for the preto daemon.

    Returns last event timestamp, daily event count, active tools, and
    pending recommendation count so the daemon can adapt its behaviour.
    """
    redis = await get_redis()

    last_event_raw, events_today_raw = await asyncio.gather(
        redis.get(f"daemon:{workspace.id}:last_event"),
        redis.get(f"daemon:{workspace.id}:events_today"),
    )
    last_event: datetime | None = None
    if last_event_raw:
        try:
            last_event = datetime.fromisoformat(
                last_event_raw.decode() if isinstance(last_event_raw, bytes) else last_event_raw
            )
        except ValueError:
            pass

    events_today = int(events_today_raw or 0)
    active_tools = await _get_active_tools(workspace.id)
    recs_pending = await _count_pending_recs(workspace.id, db)

    return TelemetryHealthResponse(
        status="ok",
        workspace_id=str(workspace.id),
        prompt_logging_enabled=bool(getattr(workspace, "log_prompts", False)),
        last_event_received=last_event,
        events_today=events_today,
        active_tools=active_tools,
        recommendations_pending=recs_pending,
    )


async def _get_active_tools(workspace_id: int) -> list[str]:
    """Return distinct tool_names seen for this workspace in the last 7 days."""
    try:
        rows = execute_query(
            "SELECT DISTINCT tool_name FROM llm_requests "
            "WHERE workspace_id = {ws:UInt32} "
            "  AND source = 'daemon' "
            "  AND timestamp >= now() - INTERVAL 7 DAY "
            "  AND tool_name != ''",
            {"ws": workspace_id},
        )
        return [r[0] for r in rows] if rows else []
    except Exception as exc:
        logger.warning("Failed to fetch active tools from ClickHouse: %s", exc)
        return []


async def _count_pending_recs(workspace_id: int, db: AsyncSession) -> int:
    """Count unseen dev recommendations for this workspace."""
    try:
        from app.models.dev_recommendation import DevRecommendation

        result = await db.execute(
            select(func.count()).where(
                DevRecommendation.workspace_id == workspace_id,
                DevRecommendation.status == "pending",
            )
        )
        return result.scalar_one_or_none() or 0
    except Exception as exc:
        logger.warning("Failed to count pending recommendations: %s", exc)
        return 0


@router.post(
    "/ingest",
    response_model=IngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest daemon telemetry batch",
)
async def ingest_telemetry(
    batch: TelemetryBatch,
    background_tasks: BackgroundTasks,
    workspace: Annotated[Workspace, Depends(get_daemon_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> IngestResponse:
    """Accept a batch of LLM telemetry events from the preto daemon.

    - Cost is always recalculated server-side; daemon-reported costs are ignored.
    - Prompt/completion content is nulled out server-side if workspace.log_prompts=False.
    - Events are bulk-inserted into ClickHouse llm_requests with source='daemon'.

    Returns HTTP 202 Accepted with accepted/rejected counts even on partial
    failure, so the daemon can retry only rejected events.
    """
    if not batch.events:
        return IngestResponse(accepted=0, rejected=0, errors=[])

    await _check_ingest_rate_limit(workspace.id, len(batch.events))

    # Guard: cap batch size to prevent oversized payloads slipping past the
    # validator (belt-and-suspenders in case the daemon is outdated).
    if len(batch.events) > 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Batch exceeds maximum size of 100 events (got {len(batch.events)})",
        )

    svc = TelemetryIngestService(db)
    response = await svc.ingest_batch(workspace=workspace, batch=batch)

    if response.rejected > 0:
        logger.warning(
            "Partial ingest failure: workspace=%s accepted=%d rejected=%d errors=%s",
            workspace.id,
            response.accepted,
            response.rejected,
            response.errors[:3],  # cap log noise
        )

    # Fire P0 session-end rules asynchronously when session summaries are present
    if batch.session_summaries and FEATURE_SESSION_END_RULES:
        session_ids = [s.session_id for s in batch.session_summaries if s.session_id]
        background_tasks.add_task(
            _run_session_end_rules,
            workspace_id=workspace.id,
            db=db,
            session_ids=session_ids or None,
        )

    return response


async def _run_session_end_rules(
    workspace_id: int,
    db: AsyncSession,
    session_ids: list[str] | None = None,
) -> None:
    """Run P0 session-end recommendation rules (background task).

    Only the 14 session-end rules fire here (not nightly/weekly rules).
    session_ids narrows detection to the sessions that just ended.
    """
    try:
        user_id = await _resolve_workspace_user_id(workspace_id, db)
        if user_id is None:
            return
        from app.services.dev_recommendation_engine import DevRecommendationEngine

        engine = DevRecommendationEngine(db)
        candidates = await engine.generate_for_workspace(
            workspace_id,
            user_id,
            lookback_days=7,
            session_end_mode=True,
            session_ids=session_ids,
        )
        await engine.upsert_recommendations(workspace_id, user_id, candidates)
        await db.commit()
        logger.debug(
            "Session-end rules fired: workspace=%s sessions=%s candidates=%d",
            workspace_id,
            len(session_ids) if session_ids else 0,
            len(candidates),
        )
    except Exception as exc:
        logger.warning("Session-end rule fire failed: %s", exc)


@router.post(
    "/heartbeat",
    response_model=HeartbeatResponse,
    summary="Daemon liveness heartbeat",
)
async def daemon_heartbeat(
    body: HeartbeatRequest,
    workspace: Annotated[Workspace, Depends(get_daemon_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> HeartbeatResponse:
    """Record a daemon heartbeat for monitoring and profile creation.

    The daemon sends this on startup and every 5 minutes. It is the signal
    used to populate last_daemon_heartbeat_at on the developer profile and
    to auto-create the profile for new developers before they visit the web UI.
    """
    profile_svc = DeveloperProfileService(db)

    # user_id is not available via daemon auth — use 0 as sentinel.
    # The profile will be claimed when the developer first logs in via the web.
    # For workspaces where we can look up the sole member, we use that user_id.
    user_id = await _resolve_workspace_user_id(workspace.id, db)

    if user_id is not None:
        await profile_svc.record_heartbeat(
            workspace_id=workspace.id,
            user_id=user_id,
            daemon_version=body.daemon_version,
            daemon_os=body.daemon_os,
        )
        await db.commit()

    return HeartbeatResponse(
        status="ok",
        workspace_id=workspace.id,
    )


async def _resolve_workspace_user_id(workspace_id: int, db: AsyncSession) -> int | None:
    """Return the user_id of the workspace owner, or None if ambiguous."""
    from sqlalchemy import select

    from app.models.workspace_member import WorkspaceMember

    result = await db.execute(
        select(WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .limit(2)
    )
    rows = result.all()
    # Only auto-resolve for single-member workspaces (typical for individual devs)
    if len(rows) == 1:
        return rows[0][0]
    return None
