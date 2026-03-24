"""Usage Explorer API endpoints (Gap #1 - CRITICAL)."""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from app.api.deps import get_current_user, get_current_workspace
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.usage import (
    UsageByDayResponse,
    UsageByEnvironmentResponse,
    UsageByFeatureResponse,
    UsageByHourResponse,
    UsageByModelResponse,
    UsageByProviderResponse,
    UsageByUserResponse,
)
from app.services.usage_service import UsageService

router = APIRouter(prefix="/usage", tags=["usage"])


def get_default_date_range() -> tuple[date, date]:
    """Get default date range (last 30 days)."""
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=30)
    return start_date, end_date


@router.get("/by-model", response_model=UsageByModelResponse)
async def get_usage_by_model(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None, description="Start date"),
    end_date: date | None = Query(None, description="End date"),
) -> UsageByModelResponse:
    """
    Get usage breakdown by model (Gap #1).

    Returns:
    - Trend data (daily cost/requests by model)
    - Summary table (total cost/requests/tokens by model)

    Cached for 10 minutes.
    """


    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    data = await usage_service.get_usage_by_model(workspace.id, start_date, end_date)

    return UsageByModelResponse(**data)


@router.get("/by-provider", response_model=UsageByProviderResponse)
async def get_usage_by_provider(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None, description="Start date"),
    end_date: date | None = Query(None, description="End date"),
) -> UsageByProviderResponse:
    """Get usage breakdown by provider (OpenAI, Anthropic, NVIDIA, etc.)."""
    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    data = await usage_service.get_usage_by_provider(workspace.id, start_date, end_date)
    return UsageByProviderResponse(**data)


@router.get("/by-feature", response_model=UsageByFeatureResponse)
async def get_usage_by_feature(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> UsageByFeatureResponse:
    """
    Get usage breakdown by feature (Gap #1).

    Features: chat, completion, embedding, etc.

    Cached for 10 minutes.
    """


    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    data = await usage_service.get_usage_by_feature(workspace.id, start_date, end_date)

    return UsageByFeatureResponse(**data)


@router.get("/by-user", response_model=UsageByUserResponse)
async def get_usage_by_user(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> UsageByUserResponse:
    """
    Get per end-user cost breakdown (Gap #1).

    Shows cost attribution by end_user_id (top 100 users).

    Cached for 10 minutes.
    """


    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    data = await usage_service.get_usage_by_user(workspace.id, start_date, end_date)

    return UsageByUserResponse(**data)


@router.get("/by-environment", response_model=UsageByEnvironmentResponse)
async def get_usage_by_environment(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> UsageByEnvironmentResponse:
    """
    Get usage breakdown by environment (production, staging, dev, etc.).

    Cached for 10 minutes.
    """
    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    data = await usage_service.get_usage_by_environment(workspace.id, start_date, end_date)

    return UsageByEnvironmentResponse(**data)


@router.get("/by-day", response_model=UsageByDayResponse)
async def get_usage_by_day(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> UsageByDayResponse:
    """
    Get daily usage with spike indicators (Gap #1).

    Marks days that are >50% above 7-day average as spikes.

    Cached for 10 minutes.
    """


    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    data = await usage_service.get_usage_by_day(workspace.id, start_date, end_date)

    return UsageByDayResponse(**data)


@router.get("/by-hour", response_model=UsageByHourResponse)
async def get_usage_by_hour(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> UsageByHourResponse:
    """
    Get hourly usage patterns with insights (Gap #1 + Gap #13).

    Returns:
    - Hourly breakdown (0-23 hours)
    - Usage insights (e.g., "70% of usage occurs between 9 AM and 1 PM")

    Insights generated automatically from usage patterns.

    Cached for 10 minutes.
    """


    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    data = await usage_service.get_usage_by_hour(workspace.id, start_date, end_date)

    return UsageByHourResponse(**data)


@router.get("/export", response_class=PlainTextResponse)
async def export_usage(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    format: str = Query(default="csv", pattern="^(csv)$"),
    view: str = Query(
        default="by-model",
        pattern="^(by-model|by-feature|by-user|by-day|by-hour|by-provider)$",
    ),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> PlainTextResponse:
    """
    Export usage data as CSV (Gap #1).

    Supports all 6 usage views:
    - by-model: Provider, model, cost, requests, tokens
    - by-feature: Feature, cost, requests, tokens
    - by-user: End user ID, cost, requests, tokens
    - by-day: Date, cost, requests
    - by-hour: Hour, requests, cost, latency
    - by-provider: Provider, cost, requests, tokens

    Returns CSV file for download.
    """


    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    usage_service = UsageService()
    csv_data = await usage_service.export_usage_csv(
        workspace.id,
        start_date,
        end_date,
        view,
    )

    return PlainTextResponse(
        content=csv_data,
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=usage-{view}-{start_date}-{end_date}.csv"
        },
    )


@router.get("/tts")
async def get_tts_breakdown(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
) -> list[dict]:
    """
    TTS/Audio usage breakdown by provider, model, and voice_id.

    Returns rows with: provider, model, voice_id, total_chars,
    request_count, total_cost_cents, estimated_audio_seconds (~150 chars/sec).
    """
    if not start_date or not end_date:
        start_date, end_date = get_default_date_range()

    from app.repositories.analytics_repo import AnalyticsRepository
    repo = AnalyticsRepository()
    return await repo.get_tts_breakdown(workspace.id, start_date, end_date)
