"""Cost allocation API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_workspace, get_db
from app.models.cost_center import CostCenter
from app.models.workspace import Workspace
from app.services.cost_allocation_service import CostAllocationService

router = APIRouter(prefix="/cost-centers", tags=["cost-allocation"])


class MappingItem(BaseModel):
    match_type: str  # 'feature', 'user', 'environment', 'model'
    match_value: str


class CostCenterCreate(BaseModel):
    name: str
    description: str | None = None
    owner_email: str | None = None
    mappings: list[MappingItem] | None = None


class CostCenterUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    owner_email: str | None = None


@router.get("")
async def list_cost_centers(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """List all cost centers for the workspace."""
    service = CostAllocationService(db)
    centers = await service.get_cost_centers(workspace.id)
    return {
        "cost_centers": [
            {
                "id": c.id,
                "name": c.name,
                "description": c.description,
                "owner_email": c.owner_email,
                "mappings": [
                    {"match_type": m.match_type, "match_value": m.match_value}
                    for m in c.mappings
                ],
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in centers
        ]
    }


@router.post("", status_code=201)
async def create_cost_center(
    body: CostCenterCreate,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Create a new cost center."""
    existing_count = await db.scalar(
        select(func.count()).where(CostCenter.workspace_id == workspace.id)
    )
    if existing_count is not None and existing_count >= 50:
        raise HTTPException(status_code=400, detail="Maximum of 50 cost centers per workspace")
    service = CostAllocationService(db)
    mappings_dicts = (
        [m.model_dump() for m in body.mappings] if body.mappings else None
    )
    center = await service.create_cost_center(
        workspace_id=workspace.id,
        name=body.name,
        description=body.description,
        owner_email=body.owner_email,
        mappings=mappings_dicts,
    )
    return {"id": center.id, "name": center.name}


@router.put("/{center_id}")
async def update_cost_center(
    center_id: int,
    body: CostCenterUpdate,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Update a cost center."""
    service = CostAllocationService(db)
    try:
        center = await service.update_cost_center(
            center_id, **body.model_dump(exclude_none=True)
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"id": center.id, "name": center.name}


@router.delete("/{center_id}", status_code=204)
async def delete_cost_center(
    center_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Delete a cost center."""
    service = CostAllocationService(db)
    try:
        await service.delete_cost_center(center_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/chargeback/export")
async def export_chargeback(
    period: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    format: str = Query(default="csv", pattern=r"^(csv|pdf)$"),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Export chargeback report as CSV or PDF."""
    service = CostAllocationService(db)

    if format == "csv":
        content = await service.generate_chargeback_csv(workspace.id, period)
        return Response(
            content=content,
            media_type="text/csv",
            headers={
                "Content-Disposition": f"attachment; filename=chargeback_{period}.csv"
            },
        )
    else:
        content = await service.generate_chargeback_pdf(workspace.id, period)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename=chargeback_{period}.pdf"
            },
        )


@router.get("/time-series")
async def get_time_series(
    period: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Get daily cost time-series by cost center for a given period."""
    service = CostAllocationService(db)
    return await service.get_time_series(workspace.id, period)


@router.get("/{center_id}/breakdown")
async def get_center_breakdown(
    center_id: int,
    period: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Get cost breakdown by model for a specific cost center."""
    service = CostAllocationService(db)
    try:
        return await service.get_breakdown(workspace.id, center_id, period)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/report")
async def get_allocation_report(
    period: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Get cost allocation report for a specific period."""
    service = CostAllocationService(db)
    return await service.allocate_costs(workspace.id, period)
