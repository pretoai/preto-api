"""Workspace endpoints with deletion support (Gap #2 CRITICAL)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.workspaces import (
    WorkspaceCreate,
    WorkspaceDeletionCancelResponse,
    WorkspaceDeletionRequest,
    WorkspaceDeletionResponse,
    WorkspaceResponse,
    WorkspaceUpdate,
)
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get(
    "",
    response_model=list[WorkspaceResponse],
    summary="List all workspaces",
    description="Get all workspaces for current user.",
)
async def list_workspaces(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceResponse]:
    """List all workspaces for current user."""
    service = WorkspaceService(db)
    workspaces = await service.get_user_workspaces(current_user.id)
    return [WorkspaceResponse(**ws) for ws in workspaces]


@router.post(
    "",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create workspace",
    description="Create a new workspace.",
)
async def create_workspace(
    request: WorkspaceCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Create new workspace."""
    service = WorkspaceService(db)
    result = await service.create_workspace(
        name=request.name,
        owner_user_id=current_user.id,
    )
    await db.commit()
    return WorkspaceResponse(**result)


@router.get(
    "/current",
    response_model=WorkspaceResponse,
    summary="Get current workspace",
    description="Get current workspace details.",
)
@require_permission("workspace:read")
async def get_current_workspace_details(
    current_member: WorkspaceMember = Depends(get_current_member),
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
@require_permission("workspace:update")
async def update_current_workspace(
    request: WorkspaceUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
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
async def schedule_current_workspace_deletion(
    request: WorkspaceDeletionRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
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
async def cancel_current_workspace_deletion(
    current_member: WorkspaceMember = Depends(get_current_member),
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


# Parameterized workspace endpoints (by ID)


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
    summary="Get workspace by ID",
    description="Get specific workspace details by ID.",
)
async def get_workspace(
    workspace_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Get workspace by ID."""
    service = WorkspaceService(db)

    # Verify user has access to this workspace
    workspaces = await service.get_user_workspaces(current_user.id)
    workspace_ids = [ws["id"] for ws in workspaces]

    if workspace_id not in workspace_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    result = await service.get_workspace(workspace_id)
    return WorkspaceResponse(**result)


@router.patch(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
    summary="Update workspace by ID",
    description="Update workspace details by ID (admin+ only).",
)
async def update_workspace_by_id(
    workspace_id: int,
    request: WorkspaceUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Update workspace by ID."""
    service = WorkspaceService(db)

    # Verify user has access to this workspace
    workspaces = await service.get_user_workspaces(current_user.id)
    workspace_ids = [ws["id"] for ws in workspaces]

    if workspace_id not in workspace_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    try:
        result = await service.update_workspace(
            workspace_id=workspace_id,
            name=request.name,
            timezone=request.timezone,
            monthly_budget=request.monthly_budget,
        )
        await db.commit()
        return WorkspaceResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.delete(
    "/{workspace_id}",
    response_model=WorkspaceDeletionResponse,
    summary="Schedule workspace deletion by ID",
    description="Schedule workspace deletion with 72-hour grace period. Owner only.",
)
async def schedule_workspace_deletion_by_id(
    workspace_id: int,
    request: WorkspaceDeletionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceDeletionResponse:
    """Schedule workspace deletion by ID."""
    service = WorkspaceService(db)

    # Verify user has access to this workspace
    workspaces = await service.get_user_workspaces(current_user.id)
    workspace_ids = [ws["id"] for ws in workspaces]

    if workspace_id not in workspace_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    # Get workspace to verify confirmation
    workspace_data = await service.get_workspace(workspace_id)
    if request.confirmation != workspace_data["name"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirmation does not match workspace name",
        )

    try:
        result = await service.schedule_deletion(
            workspace_id=workspace_id,
            requested_by_user_id=current_user.id,
            reason=request.reason,
        )
        await db.commit()
        return WorkspaceDeletionResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/{workspace_id}/cancel-deletion",
    response_model=WorkspaceDeletionCancelResponse,
    summary="Cancel workspace deletion by ID",
    description="Cancel scheduled workspace deletion within 72-hour grace period.",
)
async def cancel_workspace_deletion_by_id(
    workspace_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceDeletionCancelResponse:
    """Cancel workspace deletion by ID."""
    service = WorkspaceService(db)

    # Verify user has access to this workspace
    workspaces = await service.get_user_workspaces(current_user.id)
    workspace_ids = [ws["id"] for ws in workspaces]

    if workspace_id not in workspace_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    try:
        result = await service.cancel_deletion(
            workspace_id=workspace_id,
            cancelled_by_user_id=current_user.id,
        )
        await db.commit()
        return WorkspaceDeletionCancelResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
