"""Team management schemas with shareable invite links (Gap #9)."""

from pydantic import BaseModel, EmailStr, Field

from app.core.constants import WorkspaceRole


class TeamMemberResponse(BaseModel):
    """Team member response."""

    id: int
    user_id: int
    email: EmailStr
    name: str
    role: str
    joined_at: str


class UpdateMemberRoleRequest(BaseModel):
    """Request to update member role."""

    role: WorkspaceRole = Field(..., description="New role")


class TransferOwnershipRequest(BaseModel):
    """Request to transfer workspace ownership."""

    new_owner_user_id: int = Field(..., description="User ID of new owner")


class TransferOwnershipResponse(BaseModel):
    """Transfer ownership response."""

    previous_owner: dict
    new_owner: dict


# Shareable Invite Links (Gap #9)


class InviteLinkCreate(BaseModel):
    """Request to create shareable invite link (Gap #9)."""

    role: WorkspaceRole = Field(
        WorkspaceRole.MEMBER,
        description="Role assigned to users who join via link",
    )
    expires_in_days: int | None = Field(
        None,
        ge=1,
        le=365,
        description="Optional expiration in days (1-365)",
    )
    max_uses: int | None = Field(
        None,
        ge=1,
        le=1000,
        description="Optional maximum usage limit (1-1000)",
    )


class InviteLinkResponse(BaseModel):
    """Shareable invite link response (Gap #9)."""

    id: int
    token: str
    url: str  # Full URL for frontend
    role: str
    expires_at: str | None
    max_uses: int | None
    used_count: int
    is_active: bool
    created_at: str


class AcceptInviteLinkResponse(BaseModel):
    """Response after accepting invite link (Gap #9)."""

    workspace_id: int
    workspace_name: str
    role: str
    member_id: int
    message: str = "Successfully joined workspace!"
