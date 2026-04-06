"""Settings endpoints with data export and privacy (Gaps #3, #5)."""

import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.core.redis import get_redis
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.settings import (
    DataExportRequest,
    DataExportResponse,
    GeneralSettingsResponse,
    GeneralSettingsUpdate,
    PrivacySettingsResponse,
    PrivacySettingsUpdate,
)
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/settings", tags=["settings"])


# Privacy Settings (Gap #3)


@router.get(
    "/privacy",
    response_model=PrivacySettingsResponse,
    summary="Get privacy settings (Gap #3)",
    description="Get current privacy settings for request logging.",
)
@require_permission("settings:read")
async def get_privacy_settings(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> PrivacySettingsResponse:
    """Get privacy settings (Gap #3)."""
    return PrivacySettingsResponse(
        log_prompts=workspace.log_prompts,
        log_completions=workspace.log_completions,
    )


@router.patch(
    "/privacy",
    response_model=PrivacySettingsResponse,
    summary="Update privacy settings (Gap #3)",
    description="Update privacy settings. Disabling logging queues retroactive deletion of existing data within 24h.",
)
@require_permission("settings:update")
async def update_privacy_settings(
    request: PrivacySettingsUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> PrivacySettingsResponse:
    """
    Update privacy settings with prompt deletion queuing (Gap #3).

    When logging is disabled, existing prompts/completions are queued for
    deletion and will be removed within 24 hours by background job.
    """
    service = SettingsService(db)

    try:
        result = await service.update_privacy_settings(
            workspace_id=workspace.id,
            log_prompts=request.log_prompts,
            log_completions=request.log_completions,
        )
        await db.commit()
        return PrivacySettingsResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# General Settings


@router.get(
    "/general",
    response_model=GeneralSettingsResponse,
    summary="Get general settings",
    description="Get general workspace settings (timezone, budget).",
)
@require_permission("settings:read")
async def get_general_settings(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> GeneralSettingsResponse:
    """Get general settings."""
    return GeneralSettingsResponse(
        timezone=workspace.timezone,
        monthly_budget=workspace.monthly_budget,
    )


@router.patch(
    "/general",
    response_model=GeneralSettingsResponse,
    summary="Update general settings",
    description="Update general workspace settings.",
)
@require_permission("settings:update")
async def update_general_settings(
    request: GeneralSettingsUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> GeneralSettingsResponse:
    """Update general settings."""
    service = SettingsService(db)

    try:
        result = await service.update_general_settings(
            workspace_id=workspace.id,
            timezone=request.timezone,
            monthly_budget=request.monthly_budget,
        )
        await db.commit()
        return GeneralSettingsResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# Data Export (Gap #5 - GDPR Compliance)


@router.post(
    "/privacy/export-all",
    response_model=DataExportResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Export all data (Gap #5 - GDPR)",
    description="Queue data export for GDPR compliance. Export sent via email within 1 hour.",
)
@require_permission("settings:update")
async def export_all_data(
    request: DataExportRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DataExportResponse:
    """
    Export all workspace data (Gap #5 - GDPR compliance).

    Queues background job to export:
    - Workspace metadata
    - Team members
    - API keys (encrypted)
    - Alert rules and events
    - Recommendations
    - Request logs (if privacy allows)
    - Usage data

    Export link sent via email when ready (typically within 1 hour).
    """
    service = SettingsService(db)

    try:
        result = await service.export_all_data(
            workspace_id=workspace.id,
            requested_by_user_id=current_user.id,
        )
        await db.commit()
        return DataExportResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# Budget Settings (Phase 1 — Gap #3)


class BudgetSettingsResponse(BaseModel):
    enforcement_mode: str
    monthly_spend_cap: float | None
    current_month_spend_usd: float


class UpdateBudgetRequest(BaseModel):
    enforcement_mode: Literal["none", "soft", "hard"]
    monthly_spend_cap: float | None = None


async def _get_monthly_spend(redis_client: object, workspace_id: int) -> float:
    """Read current month's spend from Redis (ws:{id}:monthly_spend:{YYYY-MM})."""
    month_key = datetime.now(UTC).strftime("%Y-%m")
    key = f"ws:{workspace_id}:monthly_spend:{month_key}"
    value = await redis_client.get(key)  # type: ignore[attr-defined]
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


@router.get(
    "/budget",
    response_model=BudgetSettingsResponse,
    summary="Get budget enforcement settings",
)
@require_permission("settings:read")
async def get_budget_settings(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> BudgetSettingsResponse:
    """Get current budget enforcement mode and monthly spend."""
    redis_client = await get_redis()
    spend = await _get_monthly_spend(redis_client, workspace.id)
    return BudgetSettingsResponse(
        enforcement_mode=workspace.budget_enforcement_mode,
        monthly_spend_cap=workspace.monthly_spend_cap,
        current_month_spend_usd=spend,
    )


@router.put(
    "/budget",
    response_model=BudgetSettingsResponse,
    summary="Update budget enforcement settings",
)
@require_permission("settings:update")
async def update_budget_settings(
    request: UpdateBudgetRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> BudgetSettingsResponse:
    """Update budget enforcement mode and optional monthly spend cap."""
    workspace.budget_enforcement_mode = request.enforcement_mode
    workspace.monthly_spend_cap = request.monthly_spend_cap
    await db.commit()

    redis_client = await get_redis()
    spend = await _get_monthly_spend(redis_client, workspace.id)
    return BudgetSettingsResponse(
        enforcement_mode=workspace.budget_enforcement_mode,
        monthly_spend_cap=workspace.monthly_spend_cap,
        current_month_spend_usd=spend,
    )


# Cache Settings (WS7)


class CacheSettingsResponse(BaseModel):
    enabled: bool = False
    ttl_seconds: int = 3600
    max_entry_size_bytes: int = 1_048_576
    excluded_models: list[str] = []
    semantic_enabled: bool = False
    similarity_threshold: float = 0.95


class UpdateCacheRequest(BaseModel):
    enabled: bool | None = None
    ttl_seconds: int | None = None
    max_entry_size_bytes: int | None = None
    excluded_models: list[str] | None = None
    semantic_enabled: bool | None = None
    similarity_threshold: float | None = None


_CACHE_CONFIG_KEY = "ws:{ws_id}:cache_config"


async def _get_cache_config(redis_client: object, workspace_id: int) -> dict:
    """Read cache config from Redis."""
    key = _CACHE_CONFIG_KEY.format(ws_id=workspace_id)
    raw = await redis_client.get(key)  # type: ignore[attr-defined]
    if raw:
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            pass
    return CacheSettingsResponse().model_dump()


@router.get(
    "/cache",
    response_model=CacheSettingsResponse,
    summary="Get cache settings",
)
@require_permission("settings:read")
async def get_cache_settings(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> CacheSettingsResponse:
    """Get current cache configuration."""
    redis_client = await get_redis()
    config = await _get_cache_config(redis_client, workspace.id)
    return CacheSettingsResponse(**config)


@router.put(
    "/cache",
    response_model=CacheSettingsResponse,
    summary="Update cache settings",
)
@require_permission("settings:update")
async def update_cache_settings(
    request: UpdateCacheRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> CacheSettingsResponse:
    """Update cache configuration. Persisted in PostgreSQL + Redis for proxy consumption."""
    redis_client = await get_redis()
    config = await _get_cache_config(redis_client, workspace.id)

    updates = request.model_dump(exclude_none=True)
    config.update(updates)

    key = _CACHE_CONFIG_KEY.format(ws_id=workspace.id)
    await redis_client.set(key, json.dumps(config))  # type: ignore[attr-defined]

    # Also persist cache_enabled and cache_ttl_seconds in PostgreSQL
    if "enabled" in updates:
        workspace.cache_enabled = updates["enabled"]
    if "ttl_seconds" in updates:
        workspace.cache_ttl_seconds = updates["ttl_seconds"]
    await db.commit()

    return CacheSettingsResponse(**config)


class CacheStatsResponse(BaseModel):
    total_requests: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    hit_rate: float = 0.0
    estimated_savings_usd: float = 0.0


@router.get(
    "/cache/stats",
    response_model=CacheStatsResponse,
    summary="Get cache statistics",
)
@require_permission("settings:read")
async def get_cache_stats(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> CacheStatsResponse:
    """Get cache hit/miss statistics from ClickHouse."""
    from app.core.clickhouse import get_clickhouse_client

    try:
        ch = get_clickhouse_client()
        result = ch.query(
            """
            SELECT
                count(*) as total,
                countIf(cache_hit = true) as hits
            FROM llm_requests
            WHERE workspace_id = {ws_id:UInt32}
              AND timestamp >= now() - INTERVAL 30 DAY
            """,
            parameters={"ws_id": workspace.id},
        )
        row = result.first_row if result.row_count > 0 else [0, 0]
        total = int(row[0])
        hits = int(row[1])
        misses = total - hits
        hit_rate = hits / total if total > 0 else 0.0

        # Estimate savings: average cost per request * cache hits
        cost_result = ch.query(
            """
            SELECT avg(total_cost_cents) / 100.0 FROM llm_requests
            WHERE workspace_id = {ws_id:UInt32}
              AND timestamp >= now() - INTERVAL 30 DAY
              AND cache_hit = false
            """,
            parameters={"ws_id": workspace.id},
        )
        avg_cost = float(cost_result.first_row[0]) if cost_result.row_count > 0 and cost_result.first_row[0] else 0.0

        return CacheStatsResponse(
            total_requests=total,
            cache_hits=hits,
            cache_misses=misses,
            hit_rate=round(hit_rate, 4),
            estimated_savings_usd=round(avg_cost * hits, 2),
        )
    except Exception:
        return CacheStatsResponse()


@router.post(
    "/cache/flush",
    summary="Flush cached responses for this workspace",
    status_code=200,
)
@require_permission("settings:update")
async def flush_cache(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> dict:
    """
    Flush all cached responses for the workspace by publishing to Redis pub/sub.
    The proxy subscribes to cache:flush:{workspaceId} and deletes matching keys.
    """
    redis_client = await get_redis()
    channel = f"cache:flush:{workspace.id}"
    await redis_client.publish(channel, "flush")  # type: ignore[attr-defined]
    return {"flushed": True, "workspace_id": workspace.id}


# External Integrations (Fix 7)

_INTEGRATIONS_KEY = "ws:{ws_id}:integrations_config"


class IntegrationsResponse(BaseModel):
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    otel_endpoint: str = ""
    slack_webhook_url: str = ""
    pagerduty_integration_key: str = ""


class UpdateIntegrationsRequest(BaseModel):
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None
    otel_endpoint: str | None = None
    slack_webhook_url: str | None = None
    pagerduty_integration_key: str | None = None


class TestSlackRequest(BaseModel):
    slack_webhook_url: str


class TestPagerDutyRequest(BaseModel):
    pagerduty_integration_key: str


async def _get_integrations_config(redis_client: object, workspace_id: int) -> dict:
    key = _INTEGRATIONS_KEY.format(ws_id=workspace_id)
    raw = await redis_client.get(key)  # type: ignore[attr-defined]
    if raw:
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            pass
    return IntegrationsResponse().model_dump()


@router.get(
    "/integrations",
    response_model=IntegrationsResponse,
    summary="Get external integration settings",
)
@require_permission("settings:read")
async def get_integrations(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> IntegrationsResponse:
    """Get current external integration configuration."""
    redis_client = await get_redis()
    config = await _get_integrations_config(redis_client, workspace.id)
    return IntegrationsResponse(**config)


@router.put(
    "/integrations",
    response_model=IntegrationsResponse,
    summary="Save external integration settings",
)
@require_permission("settings:update")
async def update_integrations(
    request: UpdateIntegrationsRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> IntegrationsResponse:
    """Save external integration configuration."""
    redis_client = await get_redis()
    config = await _get_integrations_config(redis_client, workspace.id)

    updates = request.model_dump(exclude_none=True)
    config.update(updates)

    key = _INTEGRATIONS_KEY.format(ws_id=workspace.id)
    await redis_client.set(key, json.dumps(config))  # type: ignore[attr-defined]

    return IntegrationsResponse(**config)


@router.post(
    "/integrations/test-slack",
    summary="Send a test message to the configured Slack webhook",
)
@require_permission("settings:update")
async def test_slack(
    request: TestSlackRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
) -> dict:
    """POST to the Slack webhook URL with a test message."""
    import httpx

    if not request.slack_webhook_url:
        raise HTTPException(status_code=400, detail="No webhook URL provided")

    payload = {
        "text": ":white_check_mark: This is a test message from Preto.ai — your Slack integration is working!"
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(request.slack_webhook_url, json=payload)
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail=f"Slack returned {resp.status_code}: {resp.text}")
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Request failed: {exc}")

    return {"ok": True}


@router.post(
    "/integrations/test-pagerduty",
    summary="Send a test incident to PagerDuty",
)
@require_permission("settings:update")
async def test_pagerduty(
    request: TestPagerDutyRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
) -> dict:
    """Trigger a test PagerDuty incident then resolve it immediately."""
    from app.services.integrations.pagerduty import resolve_incident, trigger_incident

    if not request.pagerduty_integration_key:
        raise HTTPException(status_code=400, detail="No integration key provided")

    test_event = {
        "type": "test",
        "title": "Preto.ai — Test Incident",
        "message": "This is a test incident from Preto.ai. If you see this, your PagerDuty integration is working!",
        "severity": "info",
        "workspace_id": "test",
    }
    dedup_key = "preto-test-incident"
    try:
        result = await trigger_incident(request.pagerduty_integration_key, test_event, dedup_key)
        if result.get("status_code", 0) not in (200, 202):
            raise HTTPException(status_code=502, detail=f"PagerDuty returned {result.get('status_code')}")
        # Immediately resolve so it doesn't page anyone
        await resolve_incident(request.pagerduty_integration_key, dedup_key)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return {"ok": True}
