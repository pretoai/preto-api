"""
Admin pricing management endpoints.

All endpoints require authentication and Owner role.
Allows operators to:
 - Browse the auto-synced model_pricing_registry
 - Create / deactivate manual pricing overrides
 - View sync audit logs
 - Trigger a manual LiteLLM sync
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.permissions import is_workspace_owner
from app.models.workspace_member import WorkspaceMember
from app.repositories.pricing_registry_repo import PricingRegistryRepo
from app.schemas.pricing import (
    PricingOverrideCreate,
    PricingOverrideOut,
    PricingRegistryEntryOut,
    PricingSyncLogOut,
)

router = APIRouter(prefix="/admin/pricing", tags=["admin"])


def _require_owner(member: WorkspaceMember) -> None:
    """Raise 403 if the caller is not an Owner."""
    if not is_workspace_owner(member.role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner role required.",
        )


# ── Registry browse ─────────────────────────────────────────────────────────

@router.get("/registry", response_model=list[PricingRegistryEntryOut])
async def list_registry(
    provider: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    member: WorkspaceMember = Depends(get_current_member),
) -> list[PricingRegistryEntryOut]:
    """Browse the effective pricing registry with optional provider/search filters."""
    _require_owner(member)
    repo = PricingRegistryRepo()
    entries = await repo.get_all_effective(db)

    if provider:
        entries = [e for e in entries if e["provider"] == provider]
    if search:
        search_lower = search.lower()
        entries = [
            e for e in entries
            if search_lower in e["model_name"].lower() or search_lower in e["provider"].lower()
        ]

    paginated = entries[offset : offset + limit]
    return [PricingRegistryEntryOut(**e) for e in paginated]


# ── Overrides ───────────────────────────────────────────────────────────────

@router.get("/overrides", response_model=list[PricingOverrideOut])
async def list_overrides(
    db: AsyncSession = Depends(get_db),
    member: WorkspaceMember = Depends(get_current_member),
) -> list[PricingOverrideOut]:
    """List all active pricing overrides."""
    _require_owner(member)
    repo = PricingRegistryRepo()
    overrides = await repo.list_overrides(db)
    return [PricingOverrideOut.model_validate(o) for o in overrides]


@router.post("/overrides", response_model=PricingOverrideOut, status_code=status.HTTP_201_CREATED)
async def create_override(
    body: PricingOverrideCreate,
    db: AsyncSession = Depends(get_db),
    member: WorkspaceMember = Depends(get_current_member),
) -> PricingOverrideOut:
    """
    Create a manual pricing override for a model.

    Only non-NULL fields are applied; NULL fields inherit from the registry.
    Requires at least one pricing or context field.
    """
    _require_owner(member)
    repo = PricingRegistryRepo()

    data = body.model_dump(exclude_none=False)
    override = await repo.create_override(db, data)
    return PricingOverrideOut.model_validate(override)


@router.delete("/overrides/{override_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_override(
    override_id: int,
    db: AsyncSession = Depends(get_db),
    member: WorkspaceMember = Depends(get_current_member),
) -> None:
    """Deactivate a pricing override (soft-delete; does not delete the audit row)."""
    _require_owner(member)
    repo = PricingRegistryRepo()
    deleted = await repo.deactivate_override(db, override_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Override {override_id} not found or already inactive.",
        )


# ── Sync logs ───────────────────────────────────────────────────────────────

@router.get("/sync-logs", response_model=list[PricingSyncLogOut])
async def list_sync_logs(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    member: WorkspaceMember = Depends(get_current_member),
) -> list[PricingSyncLogOut]:
    """View the most recent pricing sync operations."""
    _require_owner(member)
    repo = PricingRegistryRepo()
    logs = await repo.list_sync_logs(db, limit=limit)
    return [PricingSyncLogOut.model_validate(log) for log in logs]


# ── Manual sync trigger ─────────────────────────────────────────────────────

@router.post("/sync", status_code=status.HTTP_202_ACCEPTED)
async def trigger_sync(
    member: WorkspaceMember = Depends(get_current_member),
) -> dict[str, str]:
    """
    Enqueue an immediate LiteLLM sync.
    Returns 202 Accepted; the sync runs asynchronously via Celery.
    """
    _require_owner(member)

    from app.workers.pricing_tasks import sync_litellm_pricing_task

    task = sync_litellm_pricing_task.delay()
    return {"status": "accepted", "task_id": task.id}
