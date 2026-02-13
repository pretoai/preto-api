"""Workspace endpoints with deletion support (Gap #2 CRITICAL)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.workspaces import (
    WorkspaceDeletionCancelResponse,
    WorkspaceDeletionRequest,
    WorkspaceDeletionResponse,
    WorkspaceResponse,
    WorkspaceUpdate,
)
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get(
    "/current",
    response_model=WorkspaceResponse,
    summary="Get current workspace",
    description="Get current workspace details.",
)
@require_permission("workspace:read")
async def get_current_workspace_details(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Get current workspace."""
    service = WorkspaceService(db)
    result = await service.get_workspace(workspace.id)
    return WorkspaceResponse(**result)


@router.patch(
    "/current",
    response_model=WorkspaceResponse,
    summary="Update workspace",
    description="Update workspace details (admin+ only).",
)
@require_permission("workspace:write")
async def update_workspace(
    request: WorkspaceUpdate,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Update workspace details."""
    service = WorkspaceService(db)

    try:
        result = await service.update_workspace(
            workspace_id=workspace.id,
            name=request.name,
            timezone=request.timezone,
            monthly_budget=request.monthly_budget,
        )
        await db.commit()
        return WorkspaceResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# Workspace Deletion with 72h Grace Period (Gap #2 CRITICAL)


@router.delete(
    "/current",
    response_model=WorkspaceDeletionResponse,
    summary="Schedule workspace deletion (Gap #2 CRITICAL)",
    description="Schedule workspace deletion with 72-hour grace period. Owner only.",
)
@require_permission("workspace:delete")
async def schedule_workspace_deletion(
    request: WorkspaceDeletionRequest,
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceDeletionResponse:
    """
    Schedule workspace deletion with 72-hour grace period (Gap #2 CRITICAL).

    Workspace will be marked for deletion and actually deleted after 72 hours
    by background job. During grace period, deletion can be cancelled.

    Requires workspace name confirmation to prevent accidental deletion.
    """
    # Verify confirmation matches workspace name
    if request.confirmation != workspace.name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirmation does not match workspace name",
        )

    service = WorkspaceService(db)

    try:
        result = await service.schedule_deletion(
            workspace_id=workspace.id,
            requested_by_user_id=current_user.id,
            reason=request.reason,
        )
        await db.commit()
        return WorkspaceDeletionResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/current/cancel-deletion",
    response_model=WorkspaceDeletionCancelResponse,
    summary="Cancel workspace deletion (Gap #2 CRITICAL)",
    description="Cancel scheduled workspace deletion within 72-hour grace period.",
)
@require_permission("workspace:delete")
async def cancel_workspace_deletion(
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceDeletionCancelResponse:
    """
    Cancel workspace deletion (Gap #2 CRITICAL).

    Can only cancel within 72-hour grace period.
    """
    service = WorkspaceService(db)

    try:
        result = await service.cancel_deletion(
            workspace_id=workspace.id,
            cancelled_by_user_id=current_user.id,
        )
        await db.commit()
        return WorkspaceDeletionCancelResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
