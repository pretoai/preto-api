"""Recommendation expiry task — marks stale recommendations as expired.

Runs nightly. Transitions active recommendations past their expires_at to
'expired' status so they no longer appear in the dashboard (RC-11).
Uses a Redis distributed lock to prevent overlapping runs.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.recommendation_expiry_task.recommendation_expiry_task")
def recommendation_expiry_task() -> dict:
    """Expire stale recommendations past their expires_at (RC-11)."""
    return asyncio.run(_process_expiry())


async def _process_expiry() -> dict:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.constants import RecommendationStatus
    from app.core.redis import acquire_lock, release_lock
    from app.models.recommendation import Recommendation

    lock_key = "lock:recommendation_expiry_task"
    if not await acquire_lock(lock_key, timeout=300):
        logger.warning("recommendation_expiry_task already running, skipping")
        return {"status": "skipped", "reason": "another instance is running"}

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    expired_count = 0

    try:
        async with async_session() as db:
            now = datetime.now(UTC)

            # Select active/snoozed recs past their expiry with row-level lock
            result = await db.execute(
                select(Recommendation)
                .where(
                    Recommendation.status.in_([
                        RecommendationStatus.ACTIVE.value,
                        RecommendationStatus.SNOOZED.value,
                    ]),
                    Recommendation.expires_at.isnot(None),
                    Recommendation.expires_at <= now,
                )
                .with_for_update()
            )
            stale_recs = result.scalars().all()

            for rec in stale_recs:
                rec.status = RecommendationStatus.EXPIRED.value
                expired_count += 1

            # Auto-snooze: active recs older than 30 days with no user interaction
            # → snooze for 14 days for re-evaluation
            thirty_days_ago = now - timedelta(days=30)
            stale_result = await db.execute(
                select(Recommendation).where(
                    Recommendation.status == RecommendationStatus.ACTIVE.value,
                    Recommendation.created_at <= thirty_days_ago,
                    Recommendation.dismissed_reason.is_(None),
                    Recommendation.remind_at.is_(None),
                )
            )
            stale_active = stale_result.scalars().all()
            auto_snoozed = 0
            for rec in stale_active:
                rec.status = RecommendationStatus.SNOOZED.value
                rec.remind_at = now + timedelta(days=14)
                auto_snoozed += 1

            await db.commit()

    except Exception as e:
        logger.error("Error in recommendation expiry task: %s", e)
    finally:
        await release_lock(lock_key)
        await engine.dispose()

    return {
        "expired": expired_count,
        "auto_snoozed": auto_snoozed,
        "run_at": datetime.now(UTC).isoformat(),
    }
