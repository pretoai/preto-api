"""Workspace service with deletion and 72h grace period (Gap #2 CRITICAL)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.member_repo import MemberRepository
from app.repositories.workspace_repo import WorkspaceRepository


class WorkspaceService:
    """Service for workspace operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.workspace_repo = WorkspaceRepository(db)
        self.member_repo = MemberRepository(db)

    async def get_user_workspaces(self, user_id: int) -> list[dict]:
        """
        Get all workspaces for a user.

        Args:
            user_id: User ID

        Returns:
            List of workspace dicts
        """
        workspaces = await self.workspace_repo.get_user_workspaces(user_id)
        return [
            {
                "id": ws.id,
                "name": ws.name,
                "slug": ws.slug,
                "plan": ws.plan,
                "timezone": ws.timezone,
                "monthly_budget": ws.monthly_budget,
                "log_prompts": ws.log_prompts,
                "log_completions": ws.log_completions,
                "is_active": ws.is_active,
                "deletion_scheduled_at": ws.deletion_scheduled_at.isoformat()
                if ws.deletion_scheduled_at
                else None,
                "created_at": ws.created_at.isoformat(),
            }
            for ws in workspaces
        ]

    async def create_workspace(
        self,
        name: str,
        owner_user_id: int,
    ) -> dict:
        """
        Create a new workspace.

        Args:
            name: Workspace name
            owner_user_id: User ID of workspace owner

        Returns:
            Created workspace dict
        """
        import re

        # Generate slug from name
        slug = re.sub(r"[^a-z0-9-]", "", name.lower().replace(" ", "-"))

        # Create workspace
        workspace = await self.workspace_repo.create(
            name=name,
            slug=slug,
        )

        # Create workspace membership for owner
        await self.member_repo.create(
            workspace_id=workspace.id,
            user_id=owner_user_id,
            role="owner",
        )

        return {
            "id": workspace.id,
            "name": workspace.name,
            "slug": workspace.slug,
            "plan": workspace.plan,
            "timezone": workspace.timezone,
            "monthly_budget": workspace.monthly_budget,
            "log_prompts": workspace.log_prompts,
            "log_completions": workspace.log_completions,
            "is_active": workspace.is_active,
            "deletion_scheduled_at": workspace.deletion_scheduled_at.isoformat()
            if workspace.deletion_scheduled_at
            else None,
            "created_at": workspace.created_at.isoformat(),
        }

    async def get_workspace(self, workspace_id: int) -> dict:
        """
        Get workspace details.

        Args:
            workspace_id: Workspace ID

        Returns:
            Workspace dict

        Raises:
            ValueError: If workspace not found
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        return {
            "id": workspace.id,
            "name": workspace.name,
            "slug": workspace.slug,
            "plan": workspace.plan,
            "timezone": workspace.timezone,
            "monthly_budget": workspace.monthly_budget,
            "log_prompts": workspace.log_prompts,
            "log_completions": workspace.log_completions,
            "is_active": workspace.is_active,
            "deletion_scheduled_at": workspace.deletion_scheduled_at.isoformat()
            if workspace.deletion_scheduled_at
            else None,
            "created_at": workspace.created_at.isoformat(),
        }

    async def update_workspace(
        self,
        workspace_id: int,
        name: str | None = None,
        timezone: str | None = None,
        monthly_budget: int | None = None,
    ) -> dict:
        """
        Update workspace details.

        Args:
            workspace_id: Workspace ID
            name: New workspace name
            timezone: New timezone
            monthly_budget: New monthly budget

        Returns:
            Updated workspace dict

        Raises:
            ValueError: If workspace not found
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        update_data = {}
        if name is not None:
            update_data["name"] = name
            # Update slug if name changed
            import re

            slug = re.sub(r"[^a-z0-9-]", "", name.lower().replace(" ", "-"))
            update_data["slug"] = slug

        if timezone is not None:
            update_data["timezone"] = timezone
        if monthly_budget is not None:
            update_data["monthly_budget"] = monthly_budget

        if update_data:
            workspace = await self.workspace_repo.update(workspace, **update_data)

        return await self.get_workspace(workspace.id)

    # Workspace Deletion with 72h Grace Period (Gap #2 CRITICAL)

    async def schedule_deletion(
        self,
        workspace_id: int,
        requested_by_user_id: int,
        reason: str | None = None,
    ) -> dict:
        """
        Schedule workspace deletion with 72-hour grace period (Gap #2 CRITICAL).

        Workspace will be marked for deletion and actually deleted after 72 hours
        by the workspace_deletion_task background job. During the grace period,
        deletion can be cancelled.

        Args:
            workspace_id: Workspace ID
            requested_by_user_id: User requesting deletion
            reason: Optional deletion reason

        Returns:
            Deletion schedule confirmation

        Raises:
            ValueError: If workspace not found or already scheduled
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        if workspace.deletion_scheduled_at:
            raise ValueError("Workspace deletion already scheduled")

        # Schedule deletion for 72 hours from now
        deletion_time = datetime.now(UTC) + timedelta(hours=72)

        workspace = await self.workspace_repo.update(
            workspace,
            deletion_scheduled_at=deletion_time,
            deletion_requested_by=requested_by_user_id,
            deletion_reason=reason,
        )

        # In real implementation, send email notification to all workspace members
        # Email template: workspace_deletion_scheduled.html

        return {
            "workspace_id": workspace.id,
            "status": "scheduled",
            "deletion_at": deletion_time.isoformat(),
            "grace_period_hours": 72,
            "message": f"Workspace '{workspace.name}' is scheduled for deletion on {deletion_time.strftime('%Y-%m-%d %H:%M:%S UTC')}. "
            "You can cancel this deletion within 72 hours.",
        }

    async def cancel_deletion(
        self,
        workspace_id: int,
        cancelled_by_user_id: int,
    ) -> dict:
        """
        Cancel scheduled workspace deletion (Gap #2 CRITICAL).

        Args:
            workspace_id: Workspace ID
            cancelled_by_user_id: User cancelling deletion

        Returns:
            Cancellation confirmation

        Raises:
            ValueError: If workspace not found or no deletion scheduled
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        if not workspace.deletion_scheduled_at:
            raise ValueError("No deletion scheduled for this workspace")

        # Check if grace period has expired
        deletion_time = workspace.deletion_scheduled_at
        if deletion_time.tzinfo is None:
            deletion_time = deletion_time.replace(tzinfo=UTC)
        if deletion_time <= datetime.now(UTC):
            raise ValueError(
                "Grace period has expired. Workspace deletion cannot be cancelled."
            )

        workspace = await self.workspace_repo.update(
            workspace,
            deletion_scheduled_at=None,
            deletion_requested_by=None,
            deletion_reason=None,
        )

        # In real implementation, send email notification
        # Email template: workspace_deletion_cancelled.html

        return {
            "workspace_id": workspace.id,
            "status": "active",
            "message": f"Workspace '{workspace.name}' deletion has been cancelled.",
        }

    async def execute_deletion(
        self,
        workspace_id: int,
    ) -> None:
        """
        Execute workspace deletion (called by background job after grace period).

        This is called by the workspace_deletion_task background job after
        the 72-hour grace period has expired.

        Deletes:
        - Workspace record (cascade deletes members, keys, alerts, etc.)
        - All ClickHouse data for workspace
        - All Redis cache keys for workspace

        Args:
            workspace_id: Workspace ID

        Raises:
            ValueError: If workspace not found or grace period not expired
        """
        workspace = await self.workspace_repo.get_by_id(workspace_id)
        if not workspace:
            raise ValueError("Workspace not found")

        if not workspace.deletion_scheduled_at:
            raise ValueError("No deletion scheduled for this workspace")

        del_time = workspace.deletion_scheduled_at
        if del_time.tzinfo is None:
            del_time = del_time.replace(tzinfo=UTC)
        if del_time > datetime.now(UTC):
            raise ValueError("Grace period has not expired yet")

        # Delete from ClickHouse (all request logs and metrics)
        from app.core.clickhouse import get_clickhouse_client

        ch_client = get_clickhouse_client()
        ch_client.query(
            "ALTER TABLE llm_requests DELETE WHERE workspace_id = {workspace_id:UInt32}",
            parameters={"workspace_id": workspace_id},
        )

        # Delete from PostgreSQL (cascade handles related records)
        await self.workspace_repo.delete(workspace)

        # Clear Redis cache
        from app.core.redis import get_redis

        redis_client = await get_redis()
        # Delete all cache keys for this workspace
        pattern = f"workspace:{workspace_id}:*"
        keys = await redis_client.keys(pattern)
        if keys:
            await redis_client.delete(*keys)
