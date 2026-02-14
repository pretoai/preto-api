"""Workspace repository for data access."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember


class WorkspaceRepository:
    """Repository for Workspace model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_by_id(self, workspace_id: int) -> Workspace | None:
        """Get workspace by ID."""
        result = await self.db.execute(
            select(Workspace).where(Workspace.id == workspace_id)
        )
        return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Workspace | None:
        """Get workspace by slug."""
        result = await self.db.execute(
            select(Workspace).where(Workspace.slug == slug)
        )
        return result.scalar_one_or_none()

    async def get_by_invite_token(self, token: str) -> Workspace | None:
        """Get workspace by invite link token."""
        result = await self.db.execute(
            select(Workspace).where(Workspace.invite_link_token == token)
        )
        return result.scalar_one_or_none()

    async def get_user_workspaces(self, user_id: int) -> list[Workspace]:
        """Get all workspaces for a user."""
        result = await self.db.execute(
            select(Workspace)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user_id)
            .where(Workspace.is_active == True)
        )
        return list(result.scalars().all())

    async def create(self, **kwargs) -> Workspace:
        """Create new workspace."""
        workspace = Workspace(**kwargs)
        self.db.add(workspace)
        await self.db.flush()
        await self.db.refresh(workspace)
        return workspace

    async def update(self, workspace: Workspace, **kwargs) -> Workspace:
        """Update workspace."""
        for key, value in kwargs.items():
            setattr(workspace, key, value)

        await self.db.flush()
        await self.db.refresh(workspace)
        return workspace

    async def schedule_deletion(
        self,
        workspace: Workspace,
        deletion_time: datetime,
        user_id: int,
        reason: str | None = None,
    ) -> Workspace:
        """Schedule workspace for deletion (Gap #2)."""
        workspace.deletion_scheduled_at = deletion_time
        workspace.deletion_requested_by = user_id
        workspace.deletion_reason = reason

        await self.db.flush()
        await self.db.refresh(workspace)
        return workspace

    async def cancel_deletion(self, workspace: Workspace) -> Workspace:
        """Cancel scheduled workspace deletion (Gap #2)."""
        workspace.deletion_scheduled_at = None
        workspace.deletion_requested_by = None
        workspace.deletion_reason = None

        await self.db.flush()
        await self.db.refresh(workspace)
        return workspace

    async def set_invite_link(
        self,
        workspace: Workspace,
        token: str,
        expires_at: datetime,
    ) -> Workspace:
        """Set shareable invite link (Gap #9)."""
        workspace.invite_link_token = token
        workspace.invite_link_expires_at = expires_at

        await self.db.flush()
        await self.db.refresh(workspace)
        return workspace

    async def revoke_invite_link(self, workspace: Workspace) -> Workspace:
        """Revoke shareable invite link (Gap #9)."""
        workspace.invite_link_token = None
        workspace.invite_link_expires_at = None

        await self.db.flush()
        await self.db.refresh(workspace)
        return workspace

    async def delete(self, workspace: Workspace) -> None:
        """Delete workspace."""
        await self.db.delete(workspace)
        await self.db.flush()
