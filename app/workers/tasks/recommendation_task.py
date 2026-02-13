"""Recommendation detection task (nightly)."""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.recommendation_task.detect_recommendations_task")
def detect_recommendations_task() -> dict:
    """
    Detect cost optimization recommendations (nightly at 03:00 UTC).

    Analyzes last 7 days of usage data to detect:
    1. Model downgrade opportunities
    2. Caching opportunities
    3. Prompt optimization needs
    4. Token waste detection
    5. Batch processing opportunities

    Returns:
        Dict with detection stats
    """
    return asyncio.run(_detect_recommendations())


async def _detect_recommendations() -> dict:
    """Async implementation of recommendation detection."""
    from sqlalchemy import select

    from app.models.workspace import Workspace
    from app.services.recommendation_engine import RecommendationEngine

    # Create async engine
    engine = create_async_engine(settings.database_url)
    recommendations_created = 0

    async with engine.begin() as conn:
        # Get all active workspaces
        result = await conn.execute(
            select(Workspace).where(Workspace.is_active == True)  # noqa: E712
        )
        workspaces = result.scalars().all()

        # Date range: last 7 days
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=7)

        for workspace in workspaces:
            # Create recommendation engine
            rec_engine = RecommendationEngine(conn)

            # Detect all recommendation types
            for detection_method in [
                rec_engine.detect_model_downgrade,
                rec_engine.detect_caching_opportunity,
                rec_engine.detect_prompt_optimization,
                rec_engine.detect_token_waste,
                rec_engine.detect_batch_processing,
            ]:
                try:
                    recommendations = await detection_method(
                        workspace_id=workspace.id,
                        start_date=start_date,
                        end_date=end_date,
                    )
                    recommendations_created += len(recommendations)
                except Exception as e:
                    # Log error but continue
                    print(f"Error detecting recommendations for workspace {workspace.id}: {e}")

    await engine.dispose()

    return {
        "workspaces_processed": len(workspaces),
        "recommendations_created": recommendations_created,
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
