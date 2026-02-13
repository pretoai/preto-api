"""Data retention cleanup task (nightly)."""

import asyncio
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.core.clickhouse import get_clickhouse_client
from app.workers.celery_app import celery_app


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
    from sqlalchemy.ext.asyncio import create_async_engine

    # ClickHouse cleanup
    ch_client = get_clickhouse_client()
    retention_days = getattr(settings, "data_retention_days", 90)
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=retention_days)

    # Delete old request logs
    ch_client.execute(
        "ALTER TABLE llm_requests DELETE WHERE timestamp < %(cutoff_date)s",
        {"cutoff_date": cutoff_date},
    )

    # PostgreSQL cleanup
    engine = create_async_engine(settings.database_url)

    async with engine.begin() as conn:
        # Delete expired invites (older than 30 days)
        invite_cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        result = await conn.execute(
            """
            DELETE FROM invites
            WHERE expires_at < %(cutoff)s
              AND status != 'accepted'
            """,
            {"cutoff": invite_cutoff},
        )
        expired_invites_deleted = result.rowcount

        # Keep only last 1000 alert events per workspace
        # (This is a simplified version; in production, use window functions)
        result = await conn.execute(
            """
            DELETE FROM alert_events
            WHERE id IN (
                SELECT id FROM (
                    SELECT id,
                           ROW_NUMBER() OVER (PARTITION BY workspace_id ORDER BY created_at DESC) as rn
                    FROM alert_events
                ) subq
                WHERE rn > 1000
            )
            """
        )
        old_alerts_deleted = result.rowcount

    await engine.dispose()

    return {
        "clickhouse_logs_cutoff": cutoff_date.isoformat(),
        "expired_invites_deleted": expired_invites_deleted,
        "old_alerts_deleted": old_alerts_deleted,
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
