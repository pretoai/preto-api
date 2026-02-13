"""Workspace member repository for data access."""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember


class MemberRepository:
    """Repository for WorkspaceMember model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_by_id(self, member_id: int) -> WorkspaceMember | None:
        """Get member by ID."""
        result = await self.db.execute(
            select(WorkspaceMember).where(WorkspaceMember.id == member_id)
        )
        return result.scalar_one_or_none()

    async def get_by_workspace_and_user(
        self,
        workspace_id: int,
        user_id: int,
    ) -> WorkspaceMember | None:
        """Get member by workspace and user IDs."""
        result = await self.db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_workspace_members(
        self,
        workspace_id: int,
    ) -> list[tuple[WorkspaceMember, User]]:
        """Get all members of workspace with user details."""
        result = await self.db.execute(
            select(WorkspaceMember, User)
            .join(User, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == workspace_id)
        )
        return list(result.all())

    async def get_user_workspaces(
        self,
        user_id: int,
    ) -> list[tuple[WorkspaceMember, Workspace]]:
        """Get all workspaces user is a member of."""
        result = await self.db.execute(
            select(WorkspaceMember, Workspace)
            .join(Workspace, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user_id)
        )
        return list(result.all())

    async def count_workspace_members(self, workspace_id: int) -> int:
        """Count members in workspace."""
        result = await self.db.execute(
            select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
        )
        return len(result.all())

    async def create(self, **kwargs) -> WorkspaceMember:
        """Create new workspace member."""
        member = WorkspaceMember(**kwargs)
        self.db.add(member)
        await self.db.flush()
        await self.db.refresh(member)
        return member

    async def update(self, member: WorkspaceMember, **kwargs) -> WorkspaceMember:
        """Update workspace member."""
        for key, value in kwargs.items():
            setattr(member, key, value)

        await self.db.flush()
        await self.db.refresh(member)
        return member

    async def delete(self, member: WorkspaceMember) -> None:
        """Delete workspace member."""
        await self.db.delete(member)
        await self.db.flush()

    async def delete_by_workspace(self, workspace_id: int) -> None:
        """Delete all members of workspace."""
        await self.db.execute(
            delete(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
        )
        await self.db.flush()
