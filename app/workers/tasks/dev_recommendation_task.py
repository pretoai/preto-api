"""Developer recommendation detection task (every 6 hours).

Mirrors recommendation_task.py: dispatcher acquires a distributed lock,
fans out one subtask per workspace that has developer profiles, and each
subtask calls DevRecommendationEngine.generate_for_workspace().
"""

import asyncio
import logging
from datetime import UTC, datetime

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.workers.tasks.dev_recommendation_task.detect_dev_recommendations_task",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def detect_dev_recommendations_task(self) -> dict:
    """Dispatcher: gather workspaces with developer profiles, fan out subtasks."""
    return asyncio.run(_dispatch_workspace_tasks(lookback_days=7))


@celery_app.task(
    name="app.workers.tasks.dev_recommendation_task.detect_dev_recommendations_for_workspace",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
    soft_time_limit=180,
    time_limit=240,
)
def detect_dev_recommendations_for_workspace(
    self, workspace_id: int, user_id: int, lookback_days: int = 7, include_p3: bool = False
) -> dict:
    """Per-developer subtask with independent retry budget."""
    return asyncio.run(_process_single_developer(workspace_id, user_id, lookback_days, include_p3))


async def _dispatch_workspace_tasks(lookback_days: int = 7, include_p3: bool = False) -> dict:
    """Acquire lock, enumerate developer profiles, fan out subtasks."""
    from sqlalchemy import select

    from app.core.redis import acquire_lock, release_lock
    from app.models.developer_profile import DeveloperProfile
    from app.workers.db import worker_session

    lock_key = f"lock:dev_recommendation_task:{lookback_days}d:p3={include_p3}"
    if not await acquire_lock(lock_key, timeout=1200):
        logger.warning("dev_recommendation_task(%dd, p3=%s) already running, skipping", lookback_days, include_p3)
        return {
            "status": "skipped",
            "reason": "another instance is running",
            "skipped_at": datetime.now(UTC).isoformat(),
        }

    try:
        async with worker_session() as db:
            result = await db.execute(
                select(DeveloperProfile.workspace_id, DeveloperProfile.user_id)
            )
            pairs = result.all()

        for workspace_id, user_id in pairs:
            detect_dev_recommendations_for_workspace.delay(
                workspace_id, user_id, lookback_days, include_p3
            )

        return {
            "status": "dispatched",
            "developers_dispatched": len(pairs),
            "lookback_days": lookback_days,
            "dispatched_at": datetime.now(UTC).isoformat(),
        }
    finally:
        await release_lock(lock_key)


@celery_app.task(
    name="app.workers.tasks.dev_recommendation_task.detect_dev_recommendations_weekly_task",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
)
def detect_dev_recommendations_weekly_task(self) -> dict:
    """Weekly P2 rule detection with a 14-day lookback window.

    Runs every Sunday at 04:00 UTC via Celery Beat.  Includes P1 nightly rules
    AND P2 weekly rules (14+ day lookback window trigger).
    """
    return asyncio.run(_dispatch_workspace_tasks(lookback_days=14))


@celery_app.task(
    name="app.workers.tasks.dev_recommendation_task.detect_dev_recommendations_monthly_task",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
)
def detect_dev_recommendations_monthly_task(self) -> dict:
    """Monthly P3 behavioral rule detection — 1st of month at 05:00 UTC.

    Runs P0 nightly + P1 nightly + P2 weekly + P3 monthly rules with a 30-day
    lookback window so behavioral pattern rules have enough data to detect.
    """
    return asyncio.run(_dispatch_workspace_tasks(lookback_days=30, include_p3=True))


async def _process_single_developer(
    workspace_id: int, user_id: int, lookback_days: int = 7, include_p3: bool = False
) -> dict:
    """Run recommendation engine for one developer."""
    from app.core.redis import get_cache, set_cache
    from app.services.dev_recommendation_engine import DevRecommendationEngine
    from app.workers.db import worker_session

    # Idempotency: skip if run within the last 6 hours for the same lookback window
    run_date = datetime.now(UTC).strftime("%Y-%m-%d-%H")
    idempotency_key = (
        f"dev_rec_task:ws:{workspace_id}:user:{user_id}:lb:{lookback_days}:hour:{run_date}"
    )
    if await get_cache(idempotency_key):
        logger.info(
            "Developer ws=%s user=%s already processed this hour, skipping",
            workspace_id,
            user_id,
        )
        return {
            "workspace_id": workspace_id,
            "user_id": user_id,
            "status": "skipped",
            "reason": "already processed this hour",
        }

    try:
        async with worker_session() as db:
            engine = DevRecommendationEngine(db)
            candidates = await engine.generate_for_workspace(
                workspace_id=workspace_id,
                user_id=user_id,
                lookback_days=lookback_days,
                include_p3=include_p3,
            )
            inserted = await engine.upsert_recommendations(
                workspace_id=workspace_id,
                user_id=user_id,
                candidates=candidates,
            )
            await db.commit()

        await set_cache(idempotency_key, "1", ttl=21600)  # 6 hours

        return {
            "workspace_id": workspace_id,
            "user_id": user_id,
            "candidates_detected": len(candidates),
            "recommendations_created": inserted,
            "processed_at": datetime.now(UTC).isoformat(),
        }
    except Exception as e:
        logger.error(
            "Error generating dev recommendations ws=%s user=%s: %s",
            workspace_id,
            user_id,
            e,
        )
        raise  # Celery retry
