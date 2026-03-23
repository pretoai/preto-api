"""Snooze expiry task — reactivates snoozed recommendations past their remind_at.

Runs hourly. Uses a Redis distributed lock to prevent overlapping runs (RC-05).
"""

import asyncio
import logging
from datetime import UTC, datetime

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.snooze_expiry_task.snooze_expiry_task")
def snooze_expiry_task() -> dict:
    """Reactivate snoozed recommendations whose remind_at has passed (RC-05)."""
    return asyncio.run(_process_snooze_expiry())


async def _process_snooze_expiry() -> dict:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.redis import acquire_lock, release_lock
    from app.models.recommendation import Recommendation

    lock_key = "lock:snooze_expiry_task"
    if not await acquire_lock(lock_key, timeout=300):
        logger.warning("snooze_expiry_task already running, skipping")
        return {"status": "skipped", "reason": "another instance is running"}

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    reactivated = 0

    try:
        async with async_session() as db:
            now = datetime.now(UTC)

            # Select snoozed recs past their remind_at with row-level lock
            result = await db.execute(
                select(Recommendation)
                .where(
                    Recommendation.status == "snoozed",
                    Recommendation.remind_at.isnot(None),
                    Recommendation.remind_at <= now,
                )
                .with_for_update()
            )
            expired_snoozes = result.scalars().all()

            for rec in expired_snoozes:
                rec.status = "active"
                rec.remind_at = None
                reactivated += 1

            await db.commit()

    except Exception as e:
        logger.error("Error in snooze expiry task: %s", e)
    finally:
        await release_lock(lock_key)
        await engine.dispose()

    return {
        "reactivated": reactivated,
        "run_at": datetime.now(UTC).isoformat(),
    }
