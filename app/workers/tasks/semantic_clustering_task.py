"""Weekly semantic clustering task using TF-IDF cosine similarity."""

import asyncio
from datetime import datetime, timedelta

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.semantic_clustering_task.semantic_clustering_task")
def semantic_clustering_task() -> dict:
    """Detect semantic prompt clusters using TF-IDF cosine similarity (Rule 6)."""
    return asyncio.run(_semantic_clustering())


async def _semantic_clustering() -> dict:
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy import select

    from app.config import settings
    from app.models.workspace import Workspace
    from app.services.recommendation_engine import RecommendationEngine
    from app.repositories.recommendation_repo import RecommendationRepository

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    total_recommendations = 0
    workspaces_processed = 0

    async with async_session() as db:
        result = await db.execute(select(Workspace).where(Workspace.is_active == True))  # noqa: E712
        workspaces = result.scalars().all()

        engine_svc = RecommendationEngine()
        rec_repo = RecommendationRepository(db)

        for workspace in workspaces:
            try:
                recs = await engine_svc.detect_semantic_clustering(
                    workspace.id,
                    (datetime.utcnow() - timedelta(days=30)).date(),
                    datetime.utcnow().date(),
                )
                for rec_data in recs:
                    await rec_repo.create(**rec_data, workspace_id=workspace.id)
                    total_recommendations += 1
                workspaces_processed += 1
            except Exception:
                pass

    await engine.dispose()

    return {
        "workspaces_processed": workspaces_processed,
        "recommendations_created": total_recommendations,
        "run_at": datetime.utcnow().isoformat(),
    }
