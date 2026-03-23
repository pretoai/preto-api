"""Weekly semantic clustering task using TF-IDF cosine similarity.

Routes through RecommendationService to respect excluded_keys
(dismissed/implemented/snoozed) and partial unique index (RC-10).
Uses a Redis distributed lock to prevent overlapping runs (RC-02).
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.semantic_clustering_task.semantic_clustering_task")
def semantic_clustering_task() -> dict:
    """Detect semantic prompt clusters using TF-IDF cosine similarity (Rule 6)."""
    return asyncio.run(_semantic_clustering())


async def _semantic_clustering() -> dict:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.redis import acquire_lock, release_lock
    from app.models.workspace import Workspace
    from app.repositories.recommendation_repo import RecommendationRepository
    from app.services.recommendation_engine import RecommendationEngine

    # RC-02: Distributed lock
    lock_key = "lock:semantic_clustering_task"
    if not await acquire_lock(lock_key, timeout=600):
        logger.warning("semantic_clustering_task already running, skipping")
        return {"status": "skipped", "reason": "another instance is running"}

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    total_recommendations = 0
    workspaces_processed = 0

    try:
        async with async_session() as db:
            result = await db.execute(
                select(Workspace).where(Workspace.is_active == True)  # noqa: E712
            )
            workspaces = result.scalars().all()

        for workspace in workspaces:
            try:
                async with async_session() as db:
                    engine_svc = RecommendationEngine()
                    rec_repo = RecommendationRepository(db)

                    # Get existing non-active recs to avoid duplicates (RC-10)
                    existing = await rec_repo.get_workspace_recommendations(workspace.id)
                    excluded_keys: set[tuple[str, str]] = set()
                    for rec in existing:
                        if rec.status in ("dismissed", "implemented", "snoozed"):
                            excluded_keys.add((rec.type, rec.title))

                    recs = await engine_svc.detect_semantic_clustering(
                        workspace.id,
                        (datetime.now(UTC) - timedelta(days=30)).date(),
                        datetime.now(UTC).date(),
                    )

                    for rec_data in recs:
                        rec_key = (rec_data.get("type", ""), rec_data.get("title", ""))
                        if rec_key in excluded_keys:
                            continue
                        try:
                            await rec_repo.create(**rec_data, workspace_id=workspace.id)
                            total_recommendations += 1
                        except Exception:
                            # IntegrityError from partial unique index — skip duplicate
                            await db.rollback()

                    await db.commit()
                    workspaces_processed += 1

            except Exception as e:
                logger.error(
                    "Error in semantic clustering for workspace %s: %s",
                    workspace.id,
                    e,
                )
    finally:
        await release_lock(lock_key)
        await engine.dispose()

    return {
        "workspaces_processed": workspaces_processed,
        "recommendations_created": total_recommendations,
        "run_at": datetime.now(UTC).isoformat(),
    }
