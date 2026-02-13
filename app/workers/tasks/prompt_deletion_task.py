"""Prompt deletion task for privacy compliance (Gap #3 CRITICAL)."""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.core.clickhouse import get_clickhouse_client
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.prompt_deletion_task.delete_disabled_prompts_task")
def delete_disabled_prompts_task() -> dict:
    """
    Delete prompts/completions for workspaces with privacy disabled (Gap #3 CRITICAL).

    This task runs nightly at 02:30 UTC and deletes prompt/completion data
    from ClickHouse for workspaces that have disabled logging.

    Ensures compliance with data privacy requirements by removing data
    within 24 hours of privacy setting changes.

    Returns:
        Dict with processing stats
    """
    return asyncio.run(_delete_disabled_prompts())


async def _delete_disabled_prompts() -> dict:
    """Async implementation of prompt deletion."""
    from sqlalchemy import select

    from app.models.workspace import Workspace

    # Create async engine
    engine = create_async_engine(settings.database_url)

    async with engine.begin() as conn:
        # Get workspaces with logging disabled
        result = await conn.execute(
            select(Workspace).where(
                (Workspace.log_prompts == False) | (Workspace.log_completions == False)  # noqa: E712
            )
        )
        workspaces = result.scalars().all()

    await engine.dispose()

    # Delete from ClickHouse
    ch_client = get_clickhouse_client()
    deleted_count = 0

    for workspace in workspaces:
        workspace_id = workspace.id

        # Determine what to delete
        if not workspace.log_prompts and not workspace.log_completions:
            # Delete both prompts and completions
            query = """
            ALTER TABLE llm_requests
            UPDATE prompt = '[Deleted for Privacy]', completion = '[Deleted for Privacy]'
            WHERE workspace_id = %(workspace_id)s
            """
        elif not workspace.log_prompts:
            # Delete only prompts
            query = """
            ALTER TABLE llm_requests
            UPDATE prompt = '[Deleted for Privacy]'
            WHERE workspace_id = %(workspace_id)s
            """
        else:
            # Delete only completions
            query = """
            ALTER TABLE llm_requests
            UPDATE completion = '[Deleted for Privacy]'
            WHERE workspace_id = %(workspace_id)s
            """

        ch_client.execute(query, {"workspace_id": workspace_id})
        deleted_count += 1

    return {
        "workspaces_processed": len(workspaces),
        "deletions_executed": deleted_count,
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
