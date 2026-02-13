"""Dashboard API endpoints."""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_current_workspace, get_db
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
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


@router.get("/", response_model=DashboardResponse)
async def get_dashboard(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace_data: Annotated[
        tuple[Workspace, WorkspaceMember],
        Depends(get_current_workspace),
    ],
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
    workspace, _ = workspace_data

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
    workspace_data: Annotated[
        tuple[Workspace, WorkspaceMember],
        Depends(get_current_workspace),
    ],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> DashboardKPIs:
    """
    Get KPIs only (for quick refresh).

    Cached for 5 minutes.
    """
    workspace, _ = workspace_data

    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    dashboard_service = DashboardService()
    kpis = await dashboard_service.get_kpis(workspace.id, start_date, end_date)

    return DashboardKPIs(**kpis)


@router.get("/cost-trend", response_model=list[CostTrendPoint])
async def get_cost_trend(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace_data: Annotated[
        tuple[Workspace, WorkspaceMember],
        Depends(get_current_workspace),
    ],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> list[CostTrendPoint]:
    """
    Get cost trend (daily breakdown).

    Cached for 10 minutes.
    """
    workspace, _ = workspace_data

    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    dashboard_service = DashboardService()
    data = await dashboard_service.get_cost_trend(workspace.id, start_date, end_date)

    return [CostTrendPoint(**item) for item in data]


@router.get("/cost-by-model", response_model=list[ModelCostBreakdown])
async def get_cost_by_model(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace_data: Annotated[
        tuple[Workspace, WorkspaceMember],
        Depends(get_current_workspace),
    ],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> list[ModelCostBreakdown]:
    """
    Get cost breakdown by model (top 20).

    Cached for 10 minutes.
    """
    workspace, _ = workspace_data

    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    dashboard_service = DashboardService()
    data = await dashboard_service.get_cost_by_model(workspace.id, start_date, end_date)

    return [ModelCostBreakdown(**item) for item in data]


@router.get("/recent-activity", response_model=list[RecentActivity])
async def get_recent_activity(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace_data: Annotated[
        tuple[Workspace, WorkspaceMember],
        Depends(get_current_workspace),
    ],
) -> list[RecentActivity]:
    """
    Get recent activity (last 10 requests).

    Cached for 1 minute.
    """
    workspace, _ = workspace_data

    dashboard_service = DashboardService()
    data = await dashboard_service.get_recent_activity(workspace.id)

    return [RecentActivity(**item) for item in data]


@router.post("/invalidate-cache")
async def invalidate_cache(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace_data: Annotated[
        tuple[Workspace, WorkspaceMember],
        Depends(get_current_workspace),
    ],
) -> dict[str, str]:
    """
    Invalidate dashboard cache (for debugging/testing).

    Requires authentication.
    """
    workspace, _ = workspace_data

    dashboard_service = DashboardService()
    await dashboard_service.invalidate_cache(workspace.id)

    return {"message": "Cache invalidated successfully"}
