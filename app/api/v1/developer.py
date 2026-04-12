"""Developer intelligence endpoints (/api/v1/dev/*).

All endpoints use standard JWT auth (get_current_user + get_current_workspace).
Data is sourced from ClickHouse (session/turn metrics) and PostgreSQL
(recommendations, digest, profile).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_current_workspace, get_db
from app.core.clickhouse import execute_query
from app.models.dev_recommendation import DevRecommendation
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.developer import (
    CreditProjection,
    DevDigestResponse,
    DeveloperProfileResponse,
    DeveloperProfileUpdate,
    DevOverviewResponse,
    DevProjectResponse,
    DevQuotaResponse,
    DevQuotaToolStatus,
    DevRecommendationResponse,
    DevSessionDetail,
    DevSessionListItem,
    DevToolBreakdown,
    DevToolKPI,
    DevTurnDetail,
    DismissRecommendationRequest,
    ToolConfigRequest,
)
from app.services.credit_estimator import calculate_session_efficiency_score, project_exhaustion
from app.services.developer_profile_service import DeveloperProfileService
from app.services.weekly_digest_service import WeeklyDigestService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dev", tags=["developer"])


# ---------------------------------------------------------------------------
# Overview KPIs
# ---------------------------------------------------------------------------


@router.get("/overview", response_model=DevOverviewResponse)
async def get_dev_overview(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DevOverviewResponse:
    """Return developer overview KPIs: weekly cost, sessions, recommendations."""
    week_start = _week_start()

    # Fan out ClickHouse + PostgreSQL queries concurrently
    profile_svc = DeveloperProfileService(db)
    ch_task = asyncio.get_event_loop().run_in_executor(
        None, _fetch_overview_clickhouse, workspace.id, week_start
    )
    pg_task = _fetch_active_rec_summary(db, workspace.id, current_user.id)
    profile_task = profile_svc.get_profile(current_user.id, workspace.id)

    (ch_data, rec_data, profile) = await asyncio.gather(ch_task, pg_task, profile_task)

    tool_breakdown = [
        DevToolKPI(
            tool_name=t["tool_name"],
            sessions=t["sessions"],
            cost_usd=t["cost_usd"],
            tokens=t["tokens"],
        )
        for t in ch_data.get("tool_breakdown", [])
    ]

    daily_cost = ch_data.get("daily_cost", [])

    # Build credit projection for subscription users
    credit_projection: CreditProjection | None = None
    if profile and profile.plan_types:
        # Use the first plan type found (typically one tool per developer)
        first_plan = next(iter(profile.plan_types.values()), "")
        if first_plan and first_plan != "api":
            from datetime import date

            now = datetime.now(UTC)
            period_start = date(now.year, now.month, 1)
            import calendar

            last_day = calendar.monthrange(now.year, now.month)[1]
            reset_date = date(now.year, now.month, last_day)
            period_days = max((now.date() - period_start).days, 1)
            total_tokens_week = ch_data.get("total_tokens", 0)
            credit_projection = project_exhaustion(
                plan=first_plan,
                tokens_this_period=total_tokens_week,
                period_days=min(period_days, 7),
                reset_date=reset_date,
            )

    return DevOverviewResponse(
        total_sessions_week=ch_data.get("total_sessions", 0),
        total_cost_usd_week=ch_data.get("total_cost_usd", 0.0),
        total_tokens_week=ch_data.get("total_tokens", 0),
        active_tools=ch_data.get("active_tools", []),
        active_recommendation_count=rec_data["count"],
        top_recommendation_title=rec_data.get("top_title"),
        top_recommendation_rule_code=rec_data.get("top_rule_code"),
        quota_used_pct=None,
        quota_reset_date=None,
        credit_projection=credit_projection,
        tool_breakdown=tool_breakdown,
        daily_cost_usd=daily_cost,
    )


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


@router.get("/sessions", response_model=list[DevSessionListItem])
async def list_dev_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    tool: str | None = Query(None, description="Filter by tool name"),
    days: int = Query(30, ge=1, le=90, description="Lookback window in days"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> list[DevSessionListItem]:
    """Return paginated list of developer sessions from ClickHouse."""
    since = datetime.now(UTC) - timedelta(days=days)
    tool_filter = f"AND tool_name = '{tool}'" if tool else ""
    offset = (page - 1) * page_size

    q = f"""
        SELECT
            session_id,
            anyLast(tool_name)                                AS tool_name,
            min(timestamp)                                    AS started_at,
            max(timestamp)                                    AS ended_at,
            dateDiff('second', min(timestamp), max(timestamp)) AS duration_seconds,
            count()                                           AS total_turns,
            sum(total_tokens)                                 AS total_tokens,
            round(sum(total_cost_cents) / 100, 6)             AS total_cost_usd,
            sum(cache_read_tokens)                            AS cache_read_tokens,
            sum(cache_write_tokens)                           AS cache_write_tokens,
            groupUniqArray(model)                             AS models_used,
            anyLast(plan_type)                                AS plan_type,
            anyLast(billing_mode)                             AS billing_mode,
            max(context_tokens_at_turn)                       AS peak_context_tokens,
            anyLast(git_branch)                               AS git_branch,
            anyLast(project_hash)                             AS project_hash,
            sum(prompt_tokens)                                AS total_input_tokens,
            sum(completion_tokens)                            AS total_output_tokens,
            max(context_window_pct)                           AS peak_context_pct,
            countIf(is_compaction = 1)                        AS compaction_count,
            countDistinct(arrayJoin(if(length(files_read) > 0, files_read, [''])))  AS unique_files,
            sum(length(files_read))                           AS total_file_reads
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND source IN ('daemon', 'api_poll')
          AND session_id != ''
          AND timestamp >= {{since:DateTime}}
          {tool_filter}
        GROUP BY session_id
        ORDER BY started_at DESC
        LIMIT {{limit:UInt32}} OFFSET {{offset:UInt32}}
    """
    try:
        result = execute_query(
            q,
            {
                "workspace_id": workspace.id,
                "since": since.replace(tzinfo=None),
                "limit": page_size,
                "offset": offset,
            },
        )
        sessions = []
        for row in result.result_rows:
            total_tokens = int(row[6])
            cache_read = int(row[8])
            cache_write = int(row[9])
            cache_hit_rate = cache_read / total_tokens if total_tokens > 0 else 0.0
            total_input = int(row[16])
            total_output = int(row[17])
            peak_ctx_pct = float(row[18])
            compaction_count = int(row[19])
            unique_files = int(row[20])
            total_file_reads = int(row[21])

            efficiency_score, top_issues = calculate_session_efficiency_score(
                peak_context_pct=peak_ctx_pct,
                cache_hit_rate=cache_hit_rate,
                compaction_count=compaction_count,
                total_file_reads=total_file_reads,
                unique_files=unique_files,
                total_input_tokens=total_input,
                total_output_tokens=total_output,
            )

            sessions.append(
                DevSessionListItem(
                    session_id=row[0],
                    tool_name=row[1],
                    started_at=_ensure_aware(row[2]),
                    ended_at=_ensure_aware(row[3]) if row[3] else None,
                    duration_seconds=int(row[4]) if row[4] else None,
                    total_turns=int(row[5]),
                    total_tokens=total_tokens,
                    total_cost_usd=float(row[7]),
                    cache_read_tokens=cache_read,
                    cache_write_tokens=cache_write,
                    cache_hit_rate=round(cache_hit_rate, 4),
                    models_used=list(row[10]) if row[10] else [],
                    plan_type=row[11] or "",
                    billing_mode=row[12] or "",
                    peak_context_tokens=int(row[13]),
                    git_branch=row[14] or "",
                    project=row[15] or "",  # project_hash used as display until /projects lookup
                    efficiency_score=efficiency_score,
                    top_issues=top_issues,
                )
            )
        return sessions
    except Exception:
        logger.exception("Failed to fetch sessions from ClickHouse")
        return []


@router.get("/sessions/{session_id}", response_model=DevSessionDetail)
async def get_dev_session(
    session_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
) -> DevSessionDetail:
    """Return per-turn detail for a single developer session."""
    turns_q = """
        SELECT
            session_turn_number,
            timestamp,
            model,
            prompt_tokens,
            completion_tokens,
            cache_read_tokens,
            cache_write_tokens,
            context_tokens_at_turn,
            files_read,
            files_written,
            commands_run,
            round(total_cost_cents / 100, 6)  AS cost_usd
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND session_id = {session_id:String}
          AND source IN ('daemon', 'api_poll')
        ORDER BY session_turn_number, timestamp
    """
    try:
        result = execute_query(
            turns_q,
            {"workspace_id": workspace.id, "session_id": session_id},
        )
    except Exception:
        logger.exception("Failed to fetch session detail")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="ClickHouse query failed")

    rows = result.result_rows
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    turns = []
    all_files_read: set[str] = set()
    all_files_written: set[str] = set()
    models_used: set[str] = set()
    total_cost = 0.0
    total_tokens = 0
    cache_read_total = 0
    cache_write_total = 0
    peak_context = 0
    started_at = None
    ended_at = None

    for row in rows:
        fr = list(row[8]) if row[8] else []
        fw = list(row[9]) if row[9] else []
        cr = list(row[10]) if row[10] else []
        all_files_read.update(fr)
        all_files_written.update(fw)
        models_used.add(row[2])
        cost = float(row[11])
        total_cost += cost
        input_tok = int(row[3])
        output_tok = int(row[4])
        cache_r = int(row[5])
        cache_w = int(row[6])
        ctx = int(row[7])
        total_tokens += input_tok + output_tok
        cache_read_total += cache_r
        cache_write_total += cache_w
        peak_context = max(peak_context, ctx)
        ts = _ensure_aware(row[1])
        if started_at is None or ts < started_at:
            started_at = ts
        if ended_at is None or ts > ended_at:
            ended_at = ts

        turns.append(
            DevTurnDetail(
                turn_number=int(row[0]),
                timestamp=ts,
                model=row[2],
                input_tokens=input_tok,
                output_tokens=output_tok,
                cache_read_tokens=cache_r,
                cache_write_tokens=cache_w,
                context_tokens_at_turn=ctx,
                files_read=fr,
                files_written=fw,
                commands_run=cr,
                is_compaction=False,  # determined from plan_type in future
                cost_usd=cost,
            )
        )

    cache_hit_rate = cache_read_total / total_tokens if total_tokens > 0 else 0.0

    # Fetch plan_type and billing_mode from first row that has them
    meta_q = """
        SELECT anyLast(plan_type), anyLast(billing_mode), anyLast(tool_name)
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND session_id = {session_id:String}
    """
    try:
        meta = execute_query(meta_q, {"workspace_id": workspace.id, "session_id": session_id})
        meta_row = meta.result_rows[0] if meta.result_rows else ("", "", "")
        plan_type = meta_row[0] or ""
        billing_mode = meta_row[1] or ""
        tool_name = meta_row[2] or ""
    except Exception:
        plan_type = billing_mode = tool_name = ""

    return DevSessionDetail(
        session_id=session_id,
        tool_name=tool_name,
        started_at=started_at or datetime.now(UTC),
        ended_at=ended_at,
        total_turns=len(turns),
        total_cost_usd=round(total_cost, 6),
        total_tokens=total_tokens,
        cache_read_tokens=cache_read_total,
        cache_write_tokens=cache_write_total,
        cache_hit_rate=round(cache_hit_rate, 4),
        peak_context_tokens=peak_context,
        models_used=list(models_used),
        all_files_read=list(all_files_read),
        all_files_written=list(all_files_written),
        plan_type=plan_type,
        billing_mode=billing_mode,
        turns=turns,
    )


# ---------------------------------------------------------------------------
# Tool breakdown
# ---------------------------------------------------------------------------


@router.get("/tools", response_model=list[DevToolBreakdown])
async def get_dev_tools(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[DevToolBreakdown]:
    """Return per-tool usage breakdown for the developer."""
    now = datetime.now(UTC)
    week_ago = now - timedelta(days=7)
    month_ago = now - timedelta(days=30)

    q = """
        SELECT
            tool_name,
            anyLast(plan_type)                                AS plan_type,
            anyLast(billing_mode)                             AS billing_mode,
            uniqExactIf(session_id, timestamp >= {week_ago:DateTime})   AS sessions_week,
            uniqExact(session_id)                                        AS sessions_month,
            sumIf(total_tokens, timestamp >= {week_ago:DateTime})        AS tokens_week,
            sum(total_tokens)                                            AS tokens_month,
            round(sumIf(total_cost_cents, timestamp >= {week_ago:DateTime}) / 100, 4) AS cost_usd_week,
            round(sum(total_cost_cents) / 100, 4)                        AS cost_usd_month,
            max(timestamp)                                               AS last_seen_at
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source IN ('daemon', 'api_poll')
          AND session_id != ''
          AND timestamp >= {month_ago:DateTime}
        GROUP BY tool_name
        ORDER BY cost_usd_month DESC
    """
    try:
        result = execute_query(
            q,
            {
                "workspace_id": workspace.id,
                "week_ago": week_ago.replace(tzinfo=None),
                "month_ago": month_ago.replace(tzinfo=None),
            },
        )
        profile_svc = DeveloperProfileService(db)
        profile = await profile_svc.get_profile(current_user.id, workspace.id)
        enabled_tools = set(profile.tools_enabled or []) if profile else set()

        # 5-minute heartbeat threshold for "connected"
        connected_threshold = now - timedelta(minutes=10)
        last_heartbeat = profile.last_daemon_heartbeat_at if profile else None

        tools = []
        for row in result.result_rows:
            tn = row[0]
            last_seen = _ensure_aware(row[9]) if row[9] else None
            is_connected = (
                tn in enabled_tools
                and last_heartbeat is not None
                and last_heartbeat >= connected_threshold
            )
            tokens_week = int(row[5])
            tokens_month = int(row[6])
            cache_rate_q = _quick_cache_rate(workspace.id, tn, week_ago)
            tools.append(
                DevToolBreakdown(
                    tool_name=tn,
                    plan_type=row[1] or "",
                    billing_mode=row[2] or "",
                    sessions_week=int(row[3]),
                    sessions_month=int(row[4]),
                    tokens_week=tokens_week,
                    tokens_month=tokens_month,
                    cost_usd_week=float(row[7]),
                    cost_usd_month=float(row[8]),
                    cache_hit_rate=cache_rate_q,
                    last_seen_at=last_seen,
                    is_connected=is_connected,
                )
            )
        return tools
    except Exception:
        logger.exception("Failed to fetch tool breakdown")
        return []


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------


@router.get("/recommendations", response_model=list[DevRecommendationResponse])
async def get_dev_recommendations(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
    rec_status: str | None = Query(None, alias="status"),
) -> list[DevRecommendationResponse]:
    """Return developer recommendations, optionally filtered by status."""
    from app.models.dev_recommendation_rule import DevRecommendationRule

    query = (
        select(DevRecommendation, DevRecommendationRule)
        .join(DevRecommendationRule, DevRecommendation.rule_id == DevRecommendationRule.id)
        .where(
            DevRecommendation.workspace_id == workspace.id,
            DevRecommendation.user_id == current_user.id,
        )
    )
    if rec_status:
        query = query.where(DevRecommendation.status == rec_status)
    else:
        query = query.where(DevRecommendation.status.in_(["active", "snoozed"]))

    query = query.order_by(DevRecommendation.estimated_savings_cents_monthly.desc())
    result = await db.execute(query)
    rows = result.all()

    out = []
    for rec, rule in rows:
        savings_cents = rec.estimated_savings_cents_monthly or 0
        savings_label = (
            f"~${savings_cents / 100:.0f}/mo" if savings_cents >= 100 else None
        )
        out.append(
            DevRecommendationResponse(
                id=rec.id,
                rule_code=rule.rule_code,
                rule_category=rule.category,
                tool_name=rec.tool_name,
                session_id=rec.session_id,
                title=rec.title,
                description=rec.description,
                severity=rec.severity,
                estimated_savings_cents_monthly=savings_cents,
                estimated_savings_label=savings_label,
                evidence=rec.evidence or {},
                status=rec.status,
                period_start=rec.period_start,
                period_end=rec.period_end,
                created_at=rec.created_at,
            )
        )
    return out


@router.post(
    "/recommendations/{recommendation_id}/dismiss",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def dismiss_dev_recommendation(
    recommendation_id: int,
    body: DismissRecommendationRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Dismiss a developer recommendation."""
    result = await db.execute(
        select(DevRecommendation).where(
            DevRecommendation.id == recommendation_id,
            DevRecommendation.workspace_id == workspace.id,
            DevRecommendation.user_id == current_user.id,
        )
    )
    rec = result.scalar_one_or_none()
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found")

    rec.status = "dismissed"
    rec.dismissed_at = datetime.now(UTC)
    rec.dismissed_by_user_id = current_user.id
    rec.dismissal_reason = body.reason
    await db.flush()
    await db.commit()


# ---------------------------------------------------------------------------
# Digest
# ---------------------------------------------------------------------------


@router.get("/digest/latest", response_model=DevDigestResponse)
async def get_latest_digest(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DevDigestResponse:
    """Return the most recent weekly digest for this developer."""
    svc = WeeklyDigestService(db)
    digest = await svc.get_latest_digest(workspace.id, current_user.id)
    if digest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No digest available yet")
    return DevDigestResponse(
        id=digest.id,
        workspace_id=digest.workspace_id,
        user_id=digest.user_id,
        week_start=digest.week_start,
        week_end=digest.week_end,
        total_sessions=digest.total_sessions,
        total_turns=digest.total_turns,
        total_tokens=digest.total_tokens,
        total_cost_usd=digest.total_cost_usd,
        tool_breakdown=digest.tool_breakdown or {},
        model_breakdown=digest.model_breakdown or {},
        top_recommendations=digest.top_recommendations or [],
        quota_status=digest.quota_status or {},
        wow_change_pct=digest.wow_change_pct,
        digest_data=digest.digest_data or {},
        created_at=digest.created_at,
    )


# ---------------------------------------------------------------------------
# Quota
# ---------------------------------------------------------------------------


@router.get("/quota", response_model=DevQuotaResponse)
async def get_dev_quota(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DevQuotaResponse:
    """Return quota / budget utilisation estimates per tool."""
    from datetime import date

    now = datetime.now(UTC)
    # Billing period: 1st of current month to last day
    period_start = date(now.year, now.month, 1)
    next_month = date(now.year + (now.month // 12), (now.month % 12) + 1, 1)
    period_end = next_month - timedelta(days=1)

    profile_svc = DeveloperProfileService(db)
    profile = await profile_svc.get_profile(current_user.id, workspace.id)
    billing_modes = profile.billing_modes if profile else {}
    plan_types = profile.plan_types if profile else {}

    q = """
        SELECT
            tool_name,
            round(sum(total_cost_cents) / 100, 4)  AS spent_usd
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source IN ('daemon', 'api_poll')
          AND toDate(timestamp) >= {period_start:String}
        GROUP BY tool_name
    """
    try:
        result = execute_query(
            q,
            {"workspace_id": workspace.id, "period_start": period_start.isoformat()},
        )
        tool_spends = {row[0]: float(row[1]) for row in result.result_rows}
    except Exception:
        logger.exception("Failed to fetch quota data")
        tool_spends = {}

    tools = []
    total_spent = 0.0
    for tool_name, spent in tool_spends.items():
        total_spent += spent
        bm = billing_modes.get(tool_name, "")
        pt = plan_types.get(tool_name, "")
        budget = _estimate_budget(bm, pt)
        remaining = (budget - spent) if budget is not None else None
        util_pct = (spent / budget * 100) if budget else None
        days_in_period = (period_end - period_start).days + 1
        days_elapsed = (now.date() - period_start).days + 1
        days_remaining = days_in_period - days_elapsed
        projected = (spent / days_elapsed * days_in_period) if days_elapsed > 0 else None
        overage = max(0.0, projected - budget) if (projected and budget) else None
        on_track = (util_pct or 0) < (days_elapsed / days_in_period * 100 + 10)

        tools.append(
            DevQuotaToolStatus(
                tool_name=tool_name,
                plan_type=pt,
                billing_mode=bm,
                estimated_monthly_budget_usd=budget,
                spent_this_month_usd=spent,
                remaining_usd=remaining,
                utilization_pct=round(util_pct, 1) if util_pct is not None else None,
                days_until_reset=days_remaining,
                projected_overage_usd=round(overage, 2) if overage else None,
                on_track=on_track,
            )
        )

    return DevQuotaResponse(
        tools=tools,
        billing_period_start=period_start,
        billing_period_end=period_end,
        total_spent_usd=round(total_spent, 4),
        total_budget_usd=None,  # Aggregate budget not available without billing integration
    )


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


@router.get("/projects", response_model=list[DevProjectResponse])
async def get_dev_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[DevProjectResponse]:
    """Return all projects tracked for this workspace (ordered by last activity)."""
    try:
        from app.models.developer_project import DeveloperProject

        result = await db.execute(
            select(DeveloperProject)
            .where(DeveloperProject.workspace_id == workspace.id)
            .order_by(DeveloperProject.last_seen_at.desc())
        )
        projects = result.scalars().all()
        return [
            DevProjectResponse(
                project_hash=p.project_hash,
                display_name=p.display_name,
                tool_name=p.tool_name,
                session_count=p.session_count,
                total_tokens=p.total_tokens,
                last_seen_at=p.last_seen_at,
            )
            for p in projects
        ]
    except Exception:
        logger.exception("Failed to fetch developer projects")
        return []


# ---------------------------------------------------------------------------
# Developer profile
# ---------------------------------------------------------------------------


@router.get("/profile", response_model=DeveloperProfileResponse)
async def get_dev_profile(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeveloperProfileResponse:
    """Return or create the developer profile for the current user."""
    svc = DeveloperProfileService(db)
    profile = await svc.get_or_create_profile(current_user.id, workspace.id)
    await db.commit()
    return _profile_to_response(profile)


@router.put("/profile", response_model=DeveloperProfileResponse)
async def update_dev_profile(
    body: DeveloperProfileUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeveloperProfileResponse:
    """Update developer profile settings."""
    svc = DeveloperProfileService(db)
    profile = await svc.get_or_create_profile(current_user.id, workspace.id)
    profile = await svc.update_profile(profile, **body.model_dump(exclude_none=True))
    await db.commit()
    return _profile_to_response(profile)


@router.post("/profile/tools", response_model=DeveloperProfileResponse)
async def update_tool_config(
    body: ToolConfigRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeveloperProfileResponse:
    """Add or update a single tool's configuration on the developer profile."""
    svc = DeveloperProfileService(db)
    profile = await svc.get_or_create_profile(current_user.id, workspace.id)
    profile = await svc.update_tool_config(
        profile,
        tool_name=body.tool_name,
        plan_type=body.plan_type,
        billing_mode=body.billing_mode,
        enabled=body.enabled,
    )
    await db.commit()
    return _profile_to_response(profile)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _week_start() -> datetime:
    """Return the start of the current ISO week (Monday 00:00 UTC)."""
    now = datetime.now(UTC)
    monday = now - timedelta(days=now.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


def _ensure_aware(dt: datetime) -> datetime:
    """Attach UTC timezone to naive datetimes returned by ClickHouse."""
    if dt is None:
        return dt
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _fetch_overview_clickhouse(workspace_id: int, week_start: datetime) -> dict:
    """Synchronous ClickHouse fetch for overview stats (runs in executor)."""
    try:
        q = """
            SELECT
                uniqExact(session_id)                  AS total_sessions,
                sum(total_tokens)                      AS total_tokens,
                round(sum(total_cost_cents) / 100, 4)  AS total_cost_usd,
                groupUniqArray(tool_name)              AS active_tools
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND source IN ('daemon', 'api_poll')
              AND session_id != ''
              AND timestamp >= {week_start:DateTime}
        """
        result = execute_query(
            q,
            {"workspace_id": workspace_id, "week_start": week_start.replace(tzinfo=None)},
        )
        row = result.result_rows[0] if result.result_rows else (0, 0, 0.0, [])

        # Daily cost spark
        daily_q = """
            SELECT
                toDate(timestamp)                      AS day,
                round(sum(total_cost_cents) / 100, 4)  AS cost_usd
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND source IN ('daemon', 'api_poll')
              AND timestamp >= {week_start:DateTime}
            GROUP BY day
            ORDER BY day
        """
        daily_result = execute_query(
            daily_q,
            {"workspace_id": workspace_id, "week_start": week_start.replace(tzinfo=None)},
        )
        daily_cost = [
            {"date": str(r[0]), "cost_usd": float(r[1])} for r in daily_result.result_rows
        ]

        # Tool breakdown
        tool_q = """
            SELECT
                tool_name,
                uniqExact(session_id)                  AS sessions,
                sum(total_tokens)                      AS tokens,
                round(sum(total_cost_cents) / 100, 4)  AS cost_usd
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND source IN ('daemon', 'api_poll')
              AND timestamp >= {week_start:DateTime}
            GROUP BY tool_name
            ORDER BY cost_usd DESC
        """
        tool_result = execute_query(
            tool_q,
            {"workspace_id": workspace_id, "week_start": week_start.replace(tzinfo=None)},
        )
        tool_breakdown = [
            {"tool_name": r[0], "sessions": int(r[1]), "tokens": int(r[2]), "cost_usd": float(r[3])}
            for r in tool_result.result_rows
        ]

        return {
            "total_sessions": int(row[0]),
            "total_tokens": int(row[1]),
            "total_cost_usd": float(row[2]),
            "active_tools": list(row[3]) if row[3] else [],
            "daily_cost": daily_cost,
            "tool_breakdown": tool_breakdown,
        }
    except Exception:
        logger.exception("ClickHouse overview fetch failed")
        return {}


async def _fetch_active_rec_summary(
    db: AsyncSession,
    workspace_id: int,
    user_id: int,
) -> dict:
    """Fetch count + top recommendation from PostgreSQL."""
    from app.models.dev_recommendation_rule import DevRecommendationRule

    result = await db.execute(
        select(DevRecommendation, DevRecommendationRule)
        .join(DevRecommendationRule, DevRecommendation.rule_id == DevRecommendationRule.id)
        .where(
            DevRecommendation.workspace_id == workspace_id,
            DevRecommendation.user_id == user_id,
            DevRecommendation.status == "active",
        )
        .order_by(DevRecommendation.estimated_savings_cents_monthly.desc())
        .limit(1)
    )
    row = result.first()
    if row is None:
        # Just count
        count_result = await db.execute(
            select(DevRecommendation).where(
                DevRecommendation.workspace_id == workspace_id,
                DevRecommendation.user_id == user_id,
                DevRecommendation.status == "active",
            )
        )
        count = len(count_result.scalars().all())
        return {"count": count}

    rec, rule = row
    # Count all active
    count_result = await db.execute(
        select(DevRecommendation).where(
            DevRecommendation.workspace_id == workspace_id,
            DevRecommendation.user_id == user_id,
            DevRecommendation.status == "active",
        )
    )
    count = len(count_result.scalars().all())
    return {"count": count, "top_title": rec.title, "top_rule_code": rule.rule_code}


def _quick_cache_rate(workspace_id: int, tool_name: str, since: datetime) -> float:
    """Return cache read rate for a tool over the last 7 days."""
    try:
        q = """
            SELECT sum(cache_read_tokens), sum(total_tokens)
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND tool_name = {tool_name:String}
              AND timestamp >= {since:DateTime}
        """
        r = execute_query(
            q,
            {
                "workspace_id": workspace_id,
                "tool_name": tool_name,
                "since": since.replace(tzinfo=None),
            },
        )
        if r.result_rows:
            cr, tt = r.result_rows[0]
            return round(int(cr) / int(tt), 4) if int(tt) > 0 else 0.0
    except Exception:
        pass
    return 0.0


def _estimate_budget(billing_mode: str, plan_type: str) -> float | None:
    """Return estimated monthly budget in USD based on plan type.

    Maps known Claude Code / Codex plan names to approximate USD spend.
    Returns None when unknown (no budget cap shown).
    """
    budget_map = {
        "max_5": 5.0,
        "max_20": 20.0,
        "max_40": 40.0,
        "max_100": 100.0,
        "pro": 20.0,
        "team": 25.0,
    }
    if billing_mode == "subscription" and plan_type:
        return budget_map.get(plan_type.lower())
    return None


def _profile_to_response(profile: object) -> DeveloperProfileResponse:
    return DeveloperProfileResponse(
        id=profile.id,
        user_id=profile.user_id,
        workspace_id=profile.workspace_id,
        tools_enabled=profile.tools_enabled or [],
        plan_types=profile.plan_types or {},
        billing_modes=profile.billing_modes or {},
        privacy_send_prompts=profile.privacy_send_prompts,
        privacy_send_file_paths=profile.privacy_send_file_paths,
        privacy_send_commands=profile.privacy_send_commands,
        digest_enabled=profile.digest_enabled,
        digest_day_of_week=profile.digest_day_of_week,
        last_daemon_heartbeat_at=profile.last_daemon_heartbeat_at,
        daemon_version=profile.daemon_version,
        onboarding_mode=profile.onboarding_mode,
        onboarding_completed=profile.onboarding_completed,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )
