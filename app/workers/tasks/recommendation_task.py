"""Recommendation detection task (nightly).

Dispatches per-workspace subtasks for independent retry/timeout isolation (RC-08).
Uses a Redis distributed lock to prevent overlapping runs (RC-02).
Routes through RecommendationService to respect dismissed/implemented/snoozed
exclusions (RC-01, RC-03).
"""

import asyncio
import logging
from datetime import UTC, datetime

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.workers.tasks.recommendation_task.detect_recommendations_task",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def detect_recommendations_task(self) -> dict:
    """
    Detect cost optimization recommendations (nightly at 03:00 UTC).

    Fans out per-workspace subtasks for independent retry/timeout (RC-08).
    Uses distributed lock to prevent overlapping runs (RC-02).

    Returns:
        Dict with dispatch stats
    """
    return asyncio.run(_dispatch_workspace_tasks())


@celery_app.task(
    name="app.workers.tasks.recommendation_task.detect_recommendations_for_workspace",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
    soft_time_limit=120,
    time_limit=180,
)
def detect_recommendations_for_workspace(self, workspace_id: int) -> dict:
    """Per-workspace subtask (RC-08). Each workspace gets its own retry budget."""
    return asyncio.run(_process_single_workspace(workspace_id))


async def _dispatch_workspace_tasks() -> dict:
    """Acquire lock, gather active workspaces, fan out subtasks."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.redis import acquire_lock, release_lock
    from app.models.workspace import Workspace

    # RC-02: Acquire distributed lock to prevent overlapping runs
    lock_key = "lock:recommendation_task"
    if not await acquire_lock(lock_key, timeout=600):
        logger.warning("recommendation_task already running, skipping this run")
        return {
            "status": "skipped",
            "reason": "another instance is running",
            "skipped_at": datetime.now(UTC).isoformat(),
        }

    try:
        engine = create_async_engine(settings.database_url, echo=False)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        async with async_session() as db:
            result = await db.execute(
                select(Workspace.id).where(Workspace.is_active == True)  # noqa: E712
            )
            workspace_ids = [row[0] for row in result.all()]

        await engine.dispose()

        # RC-08: Fan out per-workspace subtasks
        for wid in workspace_ids:
            detect_recommendations_for_workspace.delay(wid)

        return {
            "status": "dispatched",
            "workspaces_dispatched": len(workspace_ids),
            "dispatched_at": datetime.now(UTC).isoformat(),
        }

    finally:
        await release_lock(lock_key)


async def _process_single_workspace(workspace_id: int) -> dict:
    """Process recommendations for a single workspace in its own session."""
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.constants import RecommendationStatus
    from app.core.redis import get_cache, set_cache
    from app.services.recommendation_service import RecommendationService

    # RC-12: Idempotency guard — skip if already processed today
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    idempotency_key = f"rec_task:workspace:{workspace_id}:date:{today}"
    if await get_cache(idempotency_key):
        logger.info("Workspace %s already processed today, skipping (RC-12)", workspace_id)
        return {
            "workspace_id": workspace_id,
            "status": "skipped",
            "reason": "already processed today",
        }

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session() as db:
            service = RecommendationService(db)
            created_ids = await service.generate_recommendations_for_workspace(
                workspace_id,
                lookback_days=7,
            )

        # Mark as processed for today (TTL 24h)
        await set_cache(idempotency_key, "1", ttl=86400)

        return {
            "workspace_id": workspace_id,
            "recommendations_created": len(created_ids),
            "processed_at": datetime.now(UTC).isoformat(),
        }

    except Exception as e:
        logger.error(
            "Error generating recommendations for workspace %s: %s",
            workspace_id,
            e,
        )
        raise  # Let Celery retry handle it

    finally:
        await engine.dispose()
