"""Fallback routing configuration API endpoints."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.clickhouse import execute_query
from app.core.permissions import require_permission
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember

router = APIRouter(prefix="/fallback", tags=["fallback"])


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------


class FallbackTargetIn(BaseModel):
    provider: str
    model: str
    priority: int


class FallbackConfigIn(BaseModel):
    enabled: bool
    max_retries: int
    cooldown_ms: int
    chain: list[FallbackTargetIn]

    @field_validator("max_retries")
    @classmethod
    def validate_max_retries(cls, v: int) -> int:
        if not (1 <= v <= 5):
            raise ValueError("max_retries must be between 1 and 5")
        return v

    @field_validator("cooldown_ms")
    @classmethod
    def validate_cooldown_ms(cls, v: int) -> int:
        if not (0 <= v <= 5000):
            raise ValueError("cooldown_ms must be between 0 and 5000")
        return v


class FallbackTargetOut(BaseModel):
    id: UUID
    provider: str
    model: str
    priority: int

    model_config = {"from_attributes": True}


class FallbackConfigOut(BaseModel):
    enabled: bool
    max_retries: int
    cooldown_ms: int
    chain: list[FallbackTargetOut]

    model_config = {"from_attributes": True}


class FallbackStats(BaseModel):
    total_fallbacks: int
    successful_fallbacks: int
    success_rate: float
    avg_extra_latency_ms: float
    providers_used: list[str]


# ---------------------------------------------------------------------------
# ORM import (lazy to avoid circular imports at module load)
# ---------------------------------------------------------------------------


def _get_models():
    from app.models.fallback import FallbackChain, FallbackTarget  # noqa: PLC0415
    return FallbackChain, FallbackTarget


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _get_chain(db: AsyncSession, workspace_id: int):
    FallbackChain, FallbackTarget = _get_models()
    result = await db.execute(
        select(FallbackChain)
        .where(FallbackChain.workspace_id == workspace_id)
        .options(selectinload(FallbackChain.targets))
    )
    return result.scalar_one_or_none()


def _default_config() -> FallbackConfigOut:
    return FallbackConfigOut(enabled=False, max_retries=2, cooldown_ms=100, chain=[])


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("", response_model=FallbackConfigOut)
@require_permission("settings:read")
async def get_fallback_config(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> FallbackConfigOut:
    """Get fallback routing configuration for the workspace."""
    chain = await _get_chain(db, workspace.id)
    if chain is None:
        return _default_config()

    targets = sorted(chain.targets, key=lambda t: t.priority)
    return FallbackConfigOut(
        enabled=chain.enabled,
        max_retries=chain.max_retries,
        cooldown_ms=chain.cooldown_ms,
        chain=[
            FallbackTargetOut(
                id=t.id,
                provider=t.provider,
                model=t.model,
                priority=t.priority,
            )
            for t in targets
        ],
    )


@router.put("", response_model=FallbackConfigOut)
@require_permission("settings:write")
async def update_fallback_config(
    payload: FallbackConfigIn,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> FallbackConfigOut:
    """Upsert fallback routing configuration. Replaces the entire chain."""
    FallbackChain, FallbackTarget = _get_models()

    chain = await _get_chain(db, workspace.id)
    if chain is None:
        chain = FallbackChain(
            workspace_id=workspace.id,
            enabled=payload.enabled,
            max_retries=payload.max_retries,
            cooldown_ms=payload.cooldown_ms,
        )
        db.add(chain)
        await db.flush()  # get chain.id
    else:
        chain.enabled = payload.enabled
        chain.max_retries = payload.max_retries
        chain.cooldown_ms = payload.cooldown_ms
        # Delete existing targets so we can replace them cleanly
        await db.execute(
            delete(FallbackTarget).where(FallbackTarget.fallback_chain_id == chain.id)
        )
        await db.flush()

    new_targets: list[FallbackTarget] = []
    for t in payload.chain:
        target = FallbackTarget(
            fallback_chain_id=chain.id,
            provider=t.provider,
            model=t.model,
            priority=t.priority,
        )
        db.add(target)
        new_targets.append(target)

    await db.commit()

    return FallbackConfigOut(
        enabled=chain.enabled,
        max_retries=chain.max_retries,
        cooldown_ms=chain.cooldown_ms,
        chain=[
            FallbackTargetOut(id=t.id, provider=t.provider, model=t.model, priority=t.priority)
            for t in sorted(new_targets, key=lambda x: x.priority)
        ],
    )


@router.get("/stats", response_model=FallbackStats)
@require_permission("settings:read")
async def get_fallback_stats(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
) -> FallbackStats:
    """Return fallback routing statistics for the last 7 days."""
    rows = await execute_query(
        """
        SELECT
            countIf(fallback_applied = 1)                          AS total_fallbacks,
            countIf(fallback_applied = 1 AND status_code < 400)    AS successful_fallbacks,
            avgIf(latency_ms, fallback_applied = 1)                AS avg_extra_latency_ms,
            groupUniqArrayIf(100)(fallback_provider, fallback_applied = 1 AND fallback_provider != '')
                                                                    AS providers_used
        FROM llm_requests
        WHERE workspace_id = %(workspace_id)s
          AND timestamp >= now() - INTERVAL 7 DAY
        """,
        {"workspace_id": workspace.id},
    )

    if not rows:
        return FallbackStats(
            total_fallbacks=0,
            successful_fallbacks=0,
            success_rate=0.0,
            avg_extra_latency_ms=0.0,
            providers_used=[],
        )

    row = rows[0]
    total = int(row.get("total_fallbacks", 0))
    successful = int(row.get("successful_fallbacks", 0))
    success_rate = (successful / total * 100) if total > 0 else 0.0
    providers_raw = row.get("providers_used", [])
    providers_used = [p for p in providers_raw if p] if isinstance(providers_raw, list) else []

    return FallbackStats(
        total_fallbacks=total,
        successful_fallbacks=successful,
        success_rate=round(success_rate, 1),
        avg_extra_latency_ms=round(float(row.get("avg_extra_latency_ms", 0) or 0), 1),
        providers_used=providers_used,
    )
