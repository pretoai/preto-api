"""Workspace deletion task with 72h grace period (Gap #2 CRITICAL)."""

import asyncio
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.workspace_deletion_task.process_workspace_deletions_task")
def process_workspace_deletions_task() -> dict:
    """
    Process workspace deletions after 72-hour grace period (Gap #2 CRITICAL).

    This task runs nightly at 05:00 UTC and executes deletions for workspaces
    whose 72-hour grace period has expired.

    Deletes:
    - Workspace record (cascade deletes members, keys, alerts, etc.)
    - All ClickHouse data
    - All Redis cache keys

    Returns:
        Dict with processing stats
    """
    return asyncio.run(_process_workspace_deletions())


async def _process_workspace_deletions() -> dict:
    """Async implementation of workspace deletion."""
    from sqlalchemy import select

    from app.core.clickhouse import get_clickhouse_client
    from app.core.redis import get_redis
    from app.models.workspace import Workspace

    # Create async engine
    engine = create_async_engine(settings.database_url)
    deleted_workspaces = []

    async with engine.begin() as conn:
        # Get workspaces with expired grace periods
        now = datetime.now(timezone.utc)
        result = await conn.execute(
            select(Workspace).where(
                Workspace.deletion_scheduled_at.isnot(None),
                Workspace.deletion_scheduled_at <= now,
            )
        )
        workspaces = result.scalars().all()

        for workspace in workspaces:
            workspace_id = workspace.id
            workspace_name = workspace.name

            # Delete from ClickHouse
            ch_client = get_clickhouse_client()
            ch_client.execute(
                "ALTER TABLE llm_requests DELETE WHERE workspace_id = %(workspace_id)s",
                {"workspace_id": workspace_id},
            )

            # Delete from PostgreSQL (cascade handles related records)
            await conn.execute(
                "DELETE FROM workspaces WHERE id = %(workspace_id)s",
                {"workspace_id": workspace_id},
            )

            # Clear Redis cache
            redis_client = await get_redis()
            pattern = f"workspace:{workspace_id}:*"
            keys = await redis_client.keys(pattern)
            if keys:
                await redis_client.delete(*keys)

            deleted_workspaces.append(
                {
                    "id": workspace_id,
                    "name": workspace_name,
                    "scheduled_at": workspace.deletion_scheduled_at.isoformat(),
                }
            )

    await engine.dispose()

    # TODO: Send confirmation emails to workspace owners
    # Email template: workspace_deleted_confirmation.html

    return {
        "workspaces_deleted": len(deleted_workspaces),
        "workspaces": deleted_workspaces,
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
