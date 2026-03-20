"""Dashboard API endpoints."""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_current_workspace, get_db
from app.core.clickhouse import get_clickhouse_client
from app.models.savings import DailySavings
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.dashboard import (
    CostTrendPoint,
    DashboardKPIs,
    DashboardResponse,
    ModelCostBreakdown,
    RecentActivity,
)
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def get_default_date_range() -> tuple[date, date]:
    """Get default date range (last 30 days)."""
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=30)
    return start_date, end_date


@router.get("", response_model=DashboardResponse)
async def get_dashboard(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None, description="Start date (default: 30 days ago)"),
    end_date: date | None = Query(None, description="End date (default: today)"),
) -> DashboardResponse:
    """
    Get complete dashboard data.

    Returns:
    - KPIs (cost, requests, tokens, latency) with month-over-month comparison
    - Cost trend (daily breakdown)
    - Cost by model (top 20 models)
    - Recent activity (last 10 requests)

    Cached for performance (KPIs: 5min, others: 10min).
    """

    # Use default dates if not provided
    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    dashboard_service = DashboardService()

    # Get all dashboard data
    kpis = await dashboard_service.get_kpis(workspace.id, start_date, end_date)
    cost_trend = await dashboard_service.get_cost_trend(workspace.id, start_date, end_date)
    cost_by_model = await dashboard_service.get_cost_by_model(workspace.id, start_date, end_date)
    recent_activity = await dashboard_service.get_recent_activity(workspace.id)

    return DashboardResponse(
        kpis=DashboardKPIs(**kpis),
        cost_trend=[CostTrendPoint(**item) for item in cost_trend],
        cost_by_model=[ModelCostBreakdown(**item) for item in cost_by_model],
        recent_activity=[RecentActivity(**item) for item in recent_activity],
    )


@router.get("/kpis", response_model=DashboardKPIs)
async def get_kpis(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> DashboardKPIs:
    """
    Get KPIs only (for quick refresh).

    Cached for 5 minutes.
    """

    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    dashboard_service = DashboardService()
    kpis = await dashboard_service.get_kpis(workspace.id, start_date, end_date)

    return DashboardKPIs(**kpis)


@router.get("/cost-trend", response_model=list[CostTrendPoint])
async def get_cost_trend(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> list[CostTrendPoint]:
    """
    Get cost trend (daily breakdown).

    Cached for 10 minutes.
    """

    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    dashboard_service = DashboardService()
    data = await dashboard_service.get_cost_trend(workspace.id, start_date, end_date)

    return [CostTrendPoint(**item) for item in data]


@router.get("/cost-by-model", response_model=list[ModelCostBreakdown])
async def get_cost_by_model(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> list[ModelCostBreakdown]:
    """
    Get cost breakdown by model (top 20).

    Cached for 10 minutes.
    """

    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    dashboard_service = DashboardService()
    data = await dashboard_service.get_cost_by_model(workspace.id, start_date, end_date)

    return [ModelCostBreakdown(**item) for item in data]


@router.get("/recent-activity", response_model=list[RecentActivity])
async def get_recent_activity(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
) -> list[RecentActivity]:
    """
    Get recent activity (last 10 requests).

    Cached for 1 minute.
    """

    dashboard_service = DashboardService()
    data = await dashboard_service.get_recent_activity(workspace.id)

    return [RecentActivity(**item) for item in data]


@router.post("/invalidate-cache")
async def invalidate_cache(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
) -> dict[str, str]:
    """
    Invalidate dashboard cache (for debugging/testing).

    Requires authentication.
    """

    dashboard_service = DashboardService()
    await dashboard_service.invalidate_cache(workspace.id)

    return {"message": "Cache invalidated successfully"}


# ── Savings endpoints (Phase 1, Gap #4) ──────────────────────────────────────


class SavingsSummary(BaseModel):
    total_usd: float
    this_month_usd: float
    routing_usd: float
    caching_usd: float
    recommendation_usd: float
    routed_requests_today: int = 0
    last_updated: date | None


class SavingsDayPoint(BaseModel):
    savings_date: date
    routing_usd: float
    caching_usd: float
    recommendation_usd: float
    total_usd: float


@router.get("/savings", response_model=SavingsSummary)
async def get_savings_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SavingsSummary:
    """
    Get all-time and current-month savings summary for the workspace.

    Aggregates routing, caching, and recommendation savings from daily_savings table.
    """
    now = datetime.now()
    month_start = date(now.year, now.month, 1)

    # All-time totals
    all_time_result = await db.execute(
        select(
            func.coalesce(func.sum(DailySavings.routing_savings_usd), 0.0).label("routing"),
            func.coalesce(func.sum(DailySavings.caching_savings_usd), 0.0).label("caching"),
            func.coalesce(func.sum(DailySavings.recommendation_savings_usd), 0.0).label("recommendation"),
            func.coalesce(func.sum(DailySavings.total_savings_usd), 0.0).label("total"),
            func.max(DailySavings.savings_date).label("last_updated"),
        ).where(DailySavings.workspace_id == workspace.id)
    )
    all_time = all_time_result.one()

    # This month only
    month_result = await db.execute(
        select(func.coalesce(func.sum(DailySavings.total_savings_usd), 0.0).label("total")).where(
            DailySavings.workspace_id == workspace.id,
            DailySavings.savings_date >= month_start,
        )
    )
    this_month = month_result.scalar_one()

    # Routed requests today from ClickHouse
    routed_today = 0
    try:
        ch_client = get_clickhouse_client()
        ch_result = ch_client.query(
            """
            SELECT count(*) FROM llm_requests
            WHERE workspace_id = {wid:UInt32}
              AND routing_applied = true
              AND toDate(timestamp) = today()
            """,
            parameters={"wid": workspace.id},
        )
        routed_today = ch_result.first_row[0] if ch_result.row_count > 0 else 0
    except Exception:
        pass

    return SavingsSummary(
        total_usd=float(all_time.total),
        this_month_usd=float(this_month),
        routing_usd=float(all_time.routing),
        caching_usd=float(all_time.caching),
        recommendation_usd=float(all_time.recommendation),
        routed_requests_today=routed_today,
        last_updated=all_time.last_updated,
    )


@router.get("/savings/history", response_model=list[SavingsDayPoint])
async def get_savings_history(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
    days: int = Query(default=30, ge=1, le=365),
) -> list[SavingsDayPoint]:
    """
    Get daily savings breakdown for the last N days (default 30).
    """
    cutoff = date.today() - timedelta(days=days)
    result = await db.execute(
        select(DailySavings)
        .where(
            DailySavings.workspace_id == workspace.id,
            DailySavings.savings_date >= cutoff,
        )
        .order_by(DailySavings.savings_date.desc())
    )
    rows = result.scalars().all()

    return [
        SavingsDayPoint(
            savings_date=row.savings_date,
            routing_usd=row.routing_savings_usd,
            caching_usd=row.caching_savings_usd,
            recommendation_usd=row.recommendation_savings_usd,
            total_usd=row.total_savings_usd,
        )
        for row in rows
    ]
