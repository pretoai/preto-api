"""Team service with shareable invite links (Gap #9)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.constants import WorkspaceRole
from app.core.exceptions import PlanLimitExceededException
from app.core.security import generate_token
from app.models.invite_link import InviteLink
from app.repositories.member_repo import MemberRepository
from app.repositories.workspace_repo import WorkspaceRepository


class TeamService:
    """Service for team management operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.member_repo = MemberRepository(db)
        self.workspace_repo = WorkspaceRepository(db)

    async def get_team_members(self, workspace_id: int) -> list[dict]:
        """
        Get all team members for workspace.

        Args:
            workspace_id: Workspace ID

        Returns:
            List of team members with user details
        """
        members = await self.member_repo.get_workspace_members(workspace_id)

        return [
            {
                "id": member.id,
                "user_id": member.user_id,
                "email": member.user.email,
                "name": member.user.name,
                "role": member.role,
                "joined_at": member.created_at.isoformat(),
            }
            for member in members
        ]

    async def update_member_role(
        self,
        member_id: int,
        new_role: WorkspaceRole,
    ) -> dict:
        """
        Update team member role.

        Args:
            member_id: Member ID
            new_role: New role

        Returns:
            Updated member dict

        Raises:
            ValueError: If member not found or invalid role change
        """
        member = await self.member_repo.get_by_id(member_id)
        if not member:
            raise ValueError("Member not found")

        # Prevent changing owner role
        if member.role == WorkspaceRole.OWNER.value:
            raise ValueError("Cannot change owner role. Use transfer ownership instead.")

        member = await self.member_repo.update(member, role=new_role.value)

        return {
            "id": member.id,
            "user_id": member.user_id,
            "role": member.role,
        }

    async def remove_member(self, member_id: int) -> None:
        """
        Remove team member from workspace.

        Args:
            member_id: Member ID

        Raises:
            ValueError: If member not found or is owner
        """
        member = await self.member_repo.get_by_id(member_id)
        if not member:
            raise ValueError("Member not found")

        if member.role == WorkspaceRole.OWNER.value:
            raise ValueError("Cannot remove owner. Transfer ownership first.")

        await self.member_repo.delete(member)

    async def transfer_ownership(
        self,
        workspace_id: int,
        current_owner_id: int,
        new_owner_user_id: int,
    ) -> dict:
        """
        Transfer workspace ownership to another member.

        Args:
            workspace_id: Workspace ID
            current_owner_id: Current owner user ID
            new_owner_user_id: New owner user ID

        Returns:
            Dict with both members' updated roles

        Raises:
            ValueError: If members not found or invalid transfer
        """
        # Get current owner
        current_owner = await self.member_repo.get_by_workspace_and_user(
            workspace_id,
            current_owner_id,
        )
        if not current_owner or current_owner.role != WorkspaceRole.OWNER.value:
            raise ValueError("Current owner not found")

        # Get new owner
        new_owner = await self.member_repo.get_by_workspace_and_user(
            workspace_id,
            new_owner_user_id,
        )
        if not new_owner:
            raise ValueError("New owner not found in workspace")

        # Update roles
        await self.member_repo.update(current_owner, role=WorkspaceRole.ADMIN.value)
        await self.member_repo.update(new_owner, role=WorkspaceRole.OWNER.value)

        return {
            "previous_owner": {
                "user_id": current_owner.user_id,
                "new_role": WorkspaceRole.ADMIN.value,
            },
            "new_owner": {
                "user_id": new_owner.user_id,
                "new_role": WorkspaceRole.OWNER.value,
            },
        }

    # Shareable Invite Links (Gap #9)

    async def create_invite_link(
        self,
        workspace_id: int,
        created_by_user_id: int,
        role: WorkspaceRole = WorkspaceRole.MEMBER,
        expires_in_days: int | None = None,
        max_uses: int | None = None,
    ) -> dict:
        """
        Create shareable invite link (Gap #9).

        Only one active invite link per workspace. Creating a new link
        revokes any existing active link.

        Args:
            workspace_id: Workspace ID
            created_by_user_id: User creating the link
            role: Role assigned to users who join via link (default: MEMBER)
            expires_in_days: Optional expiration in days
            max_uses: Optional maximum usage limit

        Returns:
            Invite link dict with URL

        Raises:
            PlanLimitExceededException: If plan doesn't allow invite links
        """
        # Check plan limits (assuming all plans allow invite links for now)
        # In future, could restrict to Pro+ plans

        # Revoke any existing active link
        from sqlalchemy import select

        result = await self.db.execute(
            select(InviteLink).where(
                InviteLink.workspace_id == workspace_id,
                InviteLink.is_active == True,  # noqa: E712
            )
        )
        existing_link = result.scalar_one_or_none()

        if existing_link:
            existing_link.is_active = False
            existing_link.revoked_at = datetime.now(timezone.utc)
            existing_link.revoked_by_user_id = created_by_user_id
            await self.db.flush()

        # Generate new token
        token = generate_token(32)

        # Calculate expiration
        expires_at = None
        if expires_in_days:
            expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in_days)

        # Create invite link
        invite_link = InviteLink(
            workspace_id=workspace_id,
            created_by_user_id=created_by_user_id,
            token=token,
            role=role.value,
            expires_at=expires_at,
            max_uses=max_uses,
        )
        self.db.add(invite_link)
        await self.db.flush()
        await self.db.refresh(invite_link)

        # Build URL
        base_url = settings.frontend_url
        invite_url = f"{base_url}/join/{token}"

        return {
            "id": invite_link.id,
            "token": token,
            "url": invite_url,
            "role": invite_link.role,
            "expires_at": invite_link.expires_at.isoformat()
            if invite_link.expires_at
            else None,
            "max_uses": invite_link.max_uses,
            "used_count": invite_link.used_count,
            "is_active": invite_link.is_active,
            "created_at": invite_link.created_at.isoformat(),
        }

    async def get_invite_link(self, workspace_id: int) -> dict | None:
        """
        Get current active invite link for workspace (Gap #9).

        Args:
            workspace_id: Workspace ID

        Returns:
            Invite link dict or None if no active link
        """
        from sqlalchemy import select

        result = await self.db.execute(
            select(InviteLink).where(
                InviteLink.workspace_id == workspace_id,
                InviteLink.is_active == True,  # noqa: E712
            )
        )
        invite_link = result.scalar_one_or_none()

        if not invite_link or invite_link.is_expired:
            return None

        base_url = settings.frontend_url
        invite_url = f"{base_url}/join/{invite_link.token}"

        return {
            "id": invite_link.id,
            "token": invite_link.token,
            "url": invite_url,
            "role": invite_link.role,
            "expires_at": invite_link.expires_at.isoformat()
            if invite_link.expires_at
            else None,
            "max_uses": invite_link.max_uses,
            "used_count": invite_link.used_count,
            "is_active": invite_link.is_active,
            "created_at": invite_link.created_at.isoformat(),
        }

    async def revoke_invite_link(
        self,
        workspace_id: int,
        revoked_by_user_id: int,
    ) -> None:
        """
        Revoke current invite link (Gap #9).

        Args:
            workspace_id: Workspace ID
            revoked_by_user_id: User revoking the link

        Raises:
            ValueError: If no active link found
        """
        from sqlalchemy import select

        result = await self.db.execute(
            select(InviteLink).where(
                InviteLink.workspace_id == workspace_id,
                InviteLink.is_active == True,  # noqa: E712
            )
        )
        invite_link = result.scalar_one_or_none()

        if not invite_link:
            raise ValueError("No active invite link found")

        invite_link.is_active = False
        invite_link.revoked_at = datetime.now(timezone.utc)
        invite_link.revoked_by_user_id = revoked_by_user_id

        await self.db.flush()

    async def accept_invite_link(
        self,
        token: str,
        user_id: int,
    ) -> dict:
        """
        Accept invite link and join workspace (Gap #9).

        Args:
            token: Invite link token
            user_id: User accepting the invite

        Returns:
            Dict with workspace info and member role

        Raises:
            ValueError: If link invalid, expired, or user already member
        """
        from sqlalchemy import select

        # Get invite link
        result = await self.db.execute(
            select(InviteLink).where(
                InviteLink.token == token,
                InviteLink.is_active == True,  # noqa: E712
            )
        )
        invite_link = result.scalar_one_or_none()

        if not invite_link:
            raise ValueError("Invalid or expired invite link")

        if invite_link.is_expired:
            raise ValueError("Invite link has expired")

        # Check if user already member
        existing_member = await self.member_repo.get_by_workspace_and_user(
            invite_link.workspace_id,
            user_id,
        )
        if existing_member:
            raise ValueError("User is already a member of this workspace")

        # Check plan seat limits
        workspace = await self.workspace_repo.get_by_id(invite_link.workspace_id)
        member_count = await self.member_repo.count_workspace_members(
            invite_link.workspace_id
        )

        # Get seat limit from constants based on plan
        from app.core.constants import PLAN_LIMITS, PlanTier

        plan_tier = PlanTier(workspace.plan)
        seat_limit = PLAN_LIMITS[plan_tier].get("max_seats")

        if seat_limit and member_count >= seat_limit:
            raise PlanLimitExceededException(
                "workspace_seats",
                f"Workspace has reached maximum of {seat_limit} members for {workspace.plan} plan",
            )

        # Add user to workspace
        member = await self.member_repo.create(
            workspace_id=invite_link.workspace_id,
            user_id=user_id,
            role=invite_link.role,
        )

        # Increment usage count
        invite_link.used_count += 1
        await self.db.flush()

        return {
            "workspace_id": workspace.id,
            "workspace_name": workspace.name,
            "role": member.role,
            "member_id": member.id,
        }
