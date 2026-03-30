"""Data retention cleanup task (nightly)."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.config import settings
from app.core.clickhouse import get_clickhouse_client
from app.workers.celery_app import celery_app
from app.workers.db import worker_session


@celery_app.task(name="app.workers.tasks.retention_task.cleanup_old_data_task")
def cleanup_old_data_task() -> dict:
    """
    Clean up old data (nightly at 02:00 UTC).

    Deletes:
    - Request logs older than retention period (default: 90 days)
    - Expired invites
    - Old alert events (keep last 1000 per workspace)

    Returns:
        Dict with cleanup stats
    """
    return asyncio.run(_cleanup_old_data())


async def _cleanup_old_data() -> dict:
    """Async implementation of data cleanup."""
    # ClickHouse cleanup
    ch_client = get_clickhouse_client()
    retention_days = getattr(settings, "data_retention_days", 90)
    cutoff_date = datetime.now(UTC) - timedelta(days=retention_days)

    # Delete old request logs
    ch_client.command(
        "ALTER TABLE llm_requests DELETE WHERE timestamp < %(cutoff_date)s",
        parameters={"cutoff_date": cutoff_date},
    )

    # PostgreSQL cleanup
    async with worker_session() as db:
        # Delete expired invites (older than 30 days)
        invite_cutoff = datetime.now(UTC) - timedelta(days=30)
        result = await db.execute(
            text(
                "DELETE FROM invites"
                " WHERE expires_at < :cutoff"
                " AND status != 'accepted'"
            ),
            {"cutoff": invite_cutoff},
        )
        expired_invites_deleted = result.rowcount

        # Keep only last 1000 alert events per workspace
        # (This is a simplified version; in production, use window functions)
        result = await db.execute(
            text(
                "DELETE FROM alert_events"
                " WHERE id IN ("
                "   SELECT id FROM ("
                "     SELECT id,"
                "            ROW_NUMBER() OVER (PARTITION BY workspace_id ORDER BY created_at DESC) as rn"
                "     FROM alert_events"
                "   ) subq"
                "   WHERE rn > 1000"
                " )"
            )
        )
        old_alerts_deleted = result.rowcount

        await db.commit()

    return {
        "clickhouse_logs_cutoff": cutoff_date.isoformat(),
        "expired_invites_deleted": expired_invites_deleted,
        "old_alerts_deleted": old_alerts_deleted,
        "processed_at": datetime.now(UTC).isoformat(),
    }
