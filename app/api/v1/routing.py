"""Routing configuration API endpoints."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.clickhouse import execute_query
from app.core.permissions import require_permission
from app.models.model_pricing import ModelPricing
from app.models.routing import RoutingConfig, RoutingRule
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.routing import (
    RoutingConfigResponse,
    RoutingModelOption,
    RoutingRuleCreate,
    RoutingRuleResponse,
    UpdateRoutingConfigRequest,
)


async def _get_routing_config(db: AsyncSession, workspace_id: int) -> RoutingConfig | None:
    """Load routing config for a workspace with eager-loaded rules."""
    result = await db.execute(
        select(RoutingConfig)
        .where(RoutingConfig.workspace_id == workspace_id)
        .options(selectinload(RoutingConfig.rules))
    )
    return result.scalar_one_or_none()

router = APIRouter(prefix="/routing", tags=["routing"])


@router.get("/config", response_model=RoutingConfigResponse)
@require_permission("settings:read")
async def get_routing_config(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> RoutingConfigResponse:
    """Get routing configuration for workspace."""
    config = await _get_routing_config(db, workspace.id)
    if not config:
        return RoutingConfigResponse(
            enabled=False,
            dry_run=True,
            dry_run_override=True,
            confidence_threshold=0.6,
            mode="rule_based",
            paused_reason=None,
            simulation_ready=False,
        )

    simulation_ready = False
    if config.dry_run_override and config.enabled_at:
        elapsed = datetime.now(timezone.utc) - config.enabled_at
        simulation_ready = elapsed > timedelta(days=14)

    return RoutingConfigResponse(
        enabled=config.enabled,
        dry_run=config.dry_run,
        dry_run_override=config.dry_run_override,
        confidence_threshold=config.confidence_threshold,
        mode=config.mode,
        paused_reason=config.paused_reason,
        simulation_ready=simulation_ready,
    )


@router.put("/config", response_model=RoutingConfigResponse)
@require_permission("settings:update")
async def update_routing_config(
    request: UpdateRoutingConfigRequest,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> RoutingConfigResponse:
    """Update routing configuration."""
    config = await _get_routing_config(db, workspace.id)
    if not config:
        config = RoutingConfig(workspace_id=workspace.id)
        db.add(config)

    if request.enabled is not None:
        if request.enabled and not config.enabled:
            # First time enabling — set enabled_at for 14-day dry-run timer
            config.enabled_at = datetime.now(timezone.utc)
            config.dry_run_override = True  # force dry-run for first 14 days
        config.enabled = request.enabled

    if request.dry_run is not None:
        config.dry_run = request.dry_run

    if request.confidence_threshold is not None:
        config.confidence_threshold = request.confidence_threshold

    if request.mode is not None:
        config.mode = request.mode

    await db.commit()
    await db.refresh(config)

    simulation_ready = False
    if config.dry_run_override and config.enabled_at:
        elapsed = datetime.now(timezone.utc) - config.enabled_at
        simulation_ready = elapsed > timedelta(days=14)

    return RoutingConfigResponse(
        enabled=config.enabled,
        dry_run=config.dry_run,
        dry_run_override=config.dry_run_override,
        confidence_threshold=config.confidence_threshold,
        mode=config.mode,
        paused_reason=config.paused_reason,
        simulation_ready=simulation_ready,
    )


@router.post("/config/enable-live", status_code=status.HTTP_200_OK)
@require_permission("settings:update")
async def enable_live_routing(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Enable live routing (removes dry_run_override after 14-day simulation period)."""
    config = await _get_routing_config(db, workspace.id)
    if not config or not config.enabled:
        raise HTTPException(status_code=400, detail="Routing must be enabled first")

    if config.enabled_at and datetime.now(timezone.utc) - config.enabled_at < timedelta(days=14):
        raise HTTPException(status_code=400, detail="14-day simulation period not yet complete")

    config.dry_run_override = False
    await db.commit()
    return {"message": "Live routing enabled"}


@router.get("/dry-run-savings")
@require_permission("settings:read")
async def get_dry_run_savings(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
) -> dict:
    """
    Estimate savings if routing had been live during the current month's dry-run period.

    Queries ClickHouse for rows where routing_action = 'simulated', then projects
    savings using the 60% average cost-reduction observed on actual routed requests.
    Returns zero values when dry-run is not active or no simulated rows exist.
    """
    query = """
    SELECT
        count() AS simulated_requests,
        sum(total_cost_cents) AS baseline_cost_cents,
        min(toDate(timestamp)) AS period_start,
        max(toDate(timestamp)) AS period_end
    FROM llm_requests
    WHERE workspace_id = {workspace_id:UInt32}
      AND routing_action = 'simulated'
      AND toStartOfMonth(timestamp) = toStartOfMonth(now())
    """

    result = execute_query(query, {"workspace_id": workspace.id})
    rows = result.result_rows

    if not rows or rows[0][0] == 0:
        return {
            "simulated_requests": 0,
            "projected_savings_usd": 0.0,
            "baseline_cost_usd": 0.0,
            "projection_period_days": 0,
        }

    simulated_requests, baseline_cost_cents, period_start, period_end = rows[0]
    baseline_usd = (baseline_cost_cents or 0) / 100.0

    # Use 60% cost-reduction estimate (consistent with savings_aggregation_task)
    projected_savings_usd = round(baseline_usd * 0.60, 4)

    days = (period_end - period_start).days + 1 if period_start and period_end else 0

    return {
        "simulated_requests": int(simulated_requests),
        "projected_savings_usd": projected_savings_usd,
        "baseline_cost_usd": round(baseline_usd, 4),
        "projection_period_days": days,
    }


@router.get("/rules", response_model=list[RoutingRuleResponse])
@require_permission("settings:read")
async def list_routing_rules(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> list[RoutingRule]:
    """List all routing rules for workspace."""
    config = await _get_routing_config(db, workspace.id)
    if not config:
        return []
    return config.rules


@router.post("/rules", response_model=RoutingRuleResponse, status_code=status.HTTP_201_CREATED)
@require_permission("settings:update")
async def create_routing_rule(
    request: RoutingRuleCreate,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> RoutingRule:
    """Create a new routing rule."""
    config = await _get_routing_config(db, workspace.id)
    if not config:
        config = RoutingConfig(workspace_id=workspace.id)
        db.add(config)
        await db.flush()

    rule = RoutingRule(
        routing_config_id=config.id,
        name=request.name,
        priority=request.priority,
        max_tokens=request.max_tokens,
        min_tokens=request.min_tokens,
        target_model=request.target_model,
        target_provider=request.target_provider,
        description=request.description,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.put("/rules/{rule_id}", response_model=RoutingRuleResponse)
@require_permission("settings:update")
async def update_routing_rule(
    rule_id: int,
    request: RoutingRuleCreate,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> RoutingRule:
    """Update a routing rule."""
    config = await _get_routing_config(db, workspace.id)
    if not config:
        raise HTTPException(status_code=404, detail="Routing config not found")

    result = await db.execute(
        select(RoutingRule).where(
            RoutingRule.id == rule_id,
            RoutingRule.routing_config_id == config.id,
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    rule.name = request.name
    rule.priority = request.priority
    rule.max_tokens = request.max_tokens
    rule.min_tokens = request.min_tokens
    rule.target_model = request.target_model
    rule.target_provider = request.target_provider
    rule.description = request.description

    await db.commit()
    await db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
@require_permission("settings:update")
async def delete_routing_rule(
    rule_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a routing rule."""
    config = await _get_routing_config(db, workspace.id)
    if not config:
        raise HTTPException(status_code=404, detail="Routing config not found")

    result = await db.execute(
        select(RoutingRule).where(
            RoutingRule.id == rule_id,
            RoutingRule.routing_config_id == config.id,
            RoutingRule.is_builtin == False,  # noqa: E712
        )
    )
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found or is a built-in rule")

    await db.delete(rule)
    await db.commit()


@router.get("/models", response_model=dict[str, list[RoutingModelOption]])
@require_permission("settings:read")
async def get_routing_models(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> dict[str, list[RoutingModelOption]]:
    """Get available models grouped by provider for routing rule configuration."""
    result = await db.execute(
        select(ModelPricing)
        .where(ModelPricing.is_active == True)  # noqa: E712
        .order_by(ModelPricing.provider, ModelPricing.display_name)
    )
    rows = result.scalars().all()
    grouped: dict[str, list[RoutingModelOption]] = {}
    for row in rows:
        if row.provider not in grouped:
            grouped[row.provider] = []
        grouped[row.provider].append(RoutingModelOption(value=row.model, label=row.display_name))
    return grouped
