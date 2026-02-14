"""Team management endpoints with shareable invite links (Gap #9)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.team import (
    AcceptInviteLinkResponse,
    InviteLinkCreate,
    InviteLinkResponse,
    TeamMemberResponse,
    TransferOwnershipRequest,
    TransferOwnershipResponse,
    UpdateMemberRoleRequest,
)
from app.services.team_service import TeamService

router = APIRouter(prefix="/team", tags=["team"])


# Team Members


@router.get(
    "",
    response_model=list[TeamMemberResponse],
    summary="Get team members",
    description="Get all team members for workspace.",
)
@require_permission("team:read")
async def get_team_members(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[TeamMemberResponse]:
    """Get all team members."""
    service = TeamService(db)
    members = await service.get_team_members(workspace.id)

    return [TeamMemberResponse(**member) for member in members]


@router.patch(
    "/{member_id}/role",
    response_model=dict,
    summary="Update member role",
    description="Update team member role (admin+ only).",
)
@require_permission("team:write")
async def update_member_role(
    member_id: int,
    request: UpdateMemberRoleRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Update team member role."""
    service = TeamService(db)

    try:
        result = await service.update_member_role(member_id, request.role)
        await db.commit()
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.delete(
    "/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove team member",
    description="Remove team member from workspace (admin+ only).",
)
@require_permission("team:write")
async def remove_member(
    member_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Remove team member."""
    service = TeamService(db)

    try:
        await service.remove_member(member_id)
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/transfer-ownership",
    response_model=TransferOwnershipResponse,
    summary="Transfer workspace ownership",
    description="Transfer ownership to another member (owner only).",
)
@require_permission("team:owner")
async def transfer_ownership(
    request: TransferOwnershipRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TransferOwnershipResponse:
    """Transfer workspace ownership."""
    service = TeamService(db)

    try:
        result = await service.transfer_ownership(
            workspace_id=workspace.id,
            current_owner_id=current_user.id,
            new_owner_user_id=request.new_owner_user_id,
        )
        await db.commit()
        return TransferOwnershipResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# Shareable Invite Links (Gap #9)


@router.post(
    "/invite-link",
    response_model=InviteLinkResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create shareable invite link (Gap #9)",
    description="Create shareable invite link for workspace. Revokes any existing link.",
)
@require_permission("team:write")
async def create_invite_link(
    request: InviteLinkCreate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InviteLinkResponse:
    """Create shareable invite link (Gap #9)."""
    service = TeamService(db)

    try:
        link = await service.create_invite_link(
            workspace_id=workspace.id,
            created_by_user_id=current_user.id,
            role=request.role,
            expires_in_days=request.expires_in_days,
            max_uses=request.max_uses,
        )
        await db.commit()
        return InviteLinkResponse(**link)
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get(
    "/invite-link",
    response_model=InviteLinkResponse | None,
    summary="Get current invite link (Gap #9)",
    description="Get current active shareable invite link for workspace.",
)
@require_permission("team:read")
async def get_invite_link(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> InviteLinkResponse | None:
    """Get current invite link (Gap #9)."""
    service = TeamService(db)
    link = await service.get_invite_link(workspace.id)

    if link:
        return InviteLinkResponse(**link)
    return None


@router.delete(
    "/invite-link",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke invite link (Gap #9)",
    description="Revoke current shareable invite link.",
)
@require_permission("team:write")
async def revoke_invite_link(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Revoke invite link (Gap #9)."""
    service = TeamService(db)

    try:
        await service.revoke_invite_link(workspace.id, current_user.id)
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# Public endpoint for accepting invite link


@router.post(
    "/join/{token}",
    response_model=AcceptInviteLinkResponse,
    summary="Accept invite link (Gap #9)",
    description="Join workspace via shareable invite link (public endpoint).",
)
async def accept_invite_link(
    token: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AcceptInviteLinkResponse:
    """Accept invite link and join workspace (Gap #9)."""
    service = TeamService(db)

    try:
        result = await service.accept_invite_link(token, current_user.id)
        await db.commit()
        return AcceptInviteLinkResponse(**result)
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
