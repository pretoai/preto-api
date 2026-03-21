"""Cost comparison API endpoints."""

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_workspace
from app.services.cost_comparison_service import CostComparisonService

router = APIRouter(prefix="/comparison", tags=["comparison"])


@router.get("/providers")
async def get_provider_comparison(workspace=Depends(get_current_workspace)):
    """Get cost comparison across providers."""
    service = CostComparisonService()
    return await service.compare_workspace_costs(workspace.id)


@router.get("/models")
async def get_model_comparison(workspace=Depends(get_current_workspace)):
    """Get per-model cost comparison."""
    service = CostComparisonService()
    result = await service.compare_workspace_costs(workspace.id)
    return {"models": result["models"]}


@router.get("/what-if")
async def what_if_analysis(
    target_provider: str = Query(..., description="Target provider for what-if analysis"),
    workspace=Depends(get_current_workspace),
):
    """What-if analysis: costs if using a different provider."""
    service = CostComparisonService()
    return await service.what_if_analysis(workspace.id, target_provider)


@router.get("/migration-plan")
async def get_migration_plan(
    target_provider: str = Query(..., description="Target provider to migrate to"),
    workspace=Depends(get_current_workspace),
):
    """Get step-by-step migration plan to a target provider."""
    service = CostComparisonService()
    return await service.get_migration_plan(workspace.id, target_provider)
