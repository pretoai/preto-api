"""Agent run tracking API endpoints (Phase 2 ICP)."""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user, get_current_workspace
from app.models.user import User
from app.models.workspace import Workspace
from app.repositories.analytics_repo import AnalyticsRepository
from app.schemas.agent_runs import (
    AgentRunDetailResponse,
    AgentRunListResponse,
    AgentRunStatsResponse,
    AgentRunSummary,
)

router = APIRouter(prefix="/usage/agent-runs", tags=["agent-runs"])


def get_default_date_range() -> tuple[date, date]:
    """Get default date range (last 30 days)."""
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=30)
    return start_date, end_date


@router.get("", response_model=AgentRunListResponse)
async def list_agent_runs(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None, description="Start date"),
    end_date: date | None = Query(None, description="End date"),
    feature_tag: str | None = Query(None, description="Filter by feature tag"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
) -> AgentRunListResponse:
    """List agent runs with pagination and optional filters."""
    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    repo = AnalyticsRepository()
    runs, total = await repo.get_agent_runs(
        workspace_id=workspace.id,
        start_date=start_date,
        end_date=end_date,
        feature_tag=feature_tag,
        page=page,
        page_size=page_size,
    )

    return AgentRunListResponse(
        runs=runs,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/stats", response_model=AgentRunStatsResponse)
async def get_agent_run_stats(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None, description="Start date"),
    end_date: date | None = Query(None, description="End date"),
    feature_tag: str | None = Query(None, description="Filter by feature tag"),
) -> AgentRunStatsResponse:
    """Get aggregate statistics for agent runs."""
    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    repo = AnalyticsRepository()
    stats = await repo.get_agent_run_stats(
        workspace_id=workspace.id,
        start_date=start_date,
        end_date=end_date,
        feature_tag=feature_tag,
    )

    return AgentRunStatsResponse(**stats)


@router.get("/{run_id}", response_model=AgentRunDetailResponse)
async def get_agent_run_detail(
    run_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
) -> AgentRunDetailResponse:
    """Get detailed view of a single agent run with individual requests."""
    repo = AnalyticsRepository()
    summary, requests = await repo.get_agent_run_detail(
        workspace_id=workspace.id,
        agent_run_id=run_id,
    )

    return AgentRunDetailResponse(
        summary=summary,
        requests=requests,
    )
