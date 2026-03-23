"""Savings tracking task for implemented recommendations (nightly).

Uses a Redis distributed lock to prevent overlapping runs (RC-06).
Uses SELECT ... FOR UPDATE to prevent concurrent savings mutations (RC-09).
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.core.clickhouse import get_clickhouse_client
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.savings_tracking_task.track_recommendation_savings_task")
def track_recommendation_savings_task() -> dict:
    """
    Track actual savings from implemented recommendations (nightly at 04:00 UTC).

    Compares cost before and after implementation using real ClickHouse data.
    Uses distributed lock (RC-06) and row-level locking (RC-09).

    Returns:
        Dict with tracking stats
    """
    return asyncio.run(_track_recommendation_savings())


async def _track_recommendation_savings() -> dict:
    """Async implementation of savings tracking."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import sessionmaker

    from app.core.redis import acquire_lock, release_lock
    from app.models.recommendation import Recommendation

    # RC-06: Distributed lock
    lock_key = "lock:savings_tracking_task"
    if not await acquire_lock(lock_key, timeout=600):
        logger.warning("savings_tracking_task already running, skipping")
        return {
            "status": "skipped",
            "reason": "another instance is running",
        }

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    tracked_count = 0
    skipped_count = 0

    try:
        async with async_session() as db:
            # RC-09: Row-level lock on implemented recs needing tracking
            result = await db.execute(
                select(Recommendation)
                .where(
                    Recommendation.status == "implemented",
                    Recommendation.actual_savings_cents_monthly.is_(None),
                    Recommendation.implemented_at.isnot(None),
                )
                .with_for_update()
            )
            recommendations = result.scalars().all()

            for rec in recommendations:
                try:
                    actual_savings = await _calculate_actual_savings(rec)

                    if actual_savings is None:
                        skipped_count += 1
                        continue

                    rec.actual_savings_cents_monthly = actual_savings
                    rec.savings_calculated_at = datetime.now(UTC)
                    tracked_count += 1

                except Exception as e:
                    logger.error("Error tracking savings for recommendation %s: %s", rec.id, e)

            await db.commit()

    except Exception as e:
        logger.error("Error in savings tracking task: %s", e)
    finally:
        await release_lock(lock_key)
        await engine.dispose()

    return {
        "recommendations_tracked": tracked_count,
        "recommendations_skipped": skipped_count,
        "processed_at": datetime.now(UTC).isoformat(),
    }


async def _calculate_actual_savings(rec) -> int | None:
    """
    Calculate actual savings by comparing ClickHouse cost data before and after implementation.

    Queries the 7-day period before implementation vs 7-day period after implementation.
    Returns actual savings in cents per month, or None if insufficient data.
    """
    if not rec.implemented_at:
        return None

    implemented_at = rec.implemented_at
    before_start = implemented_at - timedelta(days=7)
    before_end = implemented_at
    after_start = implemented_at
    after_end = implemented_at + timedelta(days=7)

    # Don't calculate if less than 7 days since implementation
    if datetime.now(UTC) < after_end:
        return None

    ch_client = get_clickhouse_client()

    # Extract model/feature from recommendation evidence for filtering
    evidence = rec.evidence or {}
    model = evidence.get("model", "")
    feature = evidence.get("feature", "")

    # Build filter clause based on available evidence
    filter_clause = "workspace_id = {workspace_id:UInt32}"
    params: dict = {"workspace_id": rec.workspace_id}

    if model:
        filter_clause += " AND model = {model:String}"
        params["model"] = model
    if feature:
        filter_clause += " AND feature = {feature:String}"
        params["feature"] = feature

    # Query cost for 7 days before implementation
    before_query = f"""
    SELECT SUM(total_cost_cents) as total_cost, COUNT(*) as request_count
    FROM llm_requests
    WHERE {filter_clause}
      AND timestamp >= {{before_start:DateTime}}
      AND timestamp < {{before_end:DateTime}}
    """
    params_before = {**params, "before_start": before_start, "before_end": before_end}
    before_result = ch_client.query(before_query, parameters=params_before)

    before_cost = before_result.first_row[0] if before_result.row_count > 0 and before_result.first_row[0] else 0
    before_count = before_result.first_row[1] if before_result.row_count > 0 and before_result.first_row[1] else 0

    # No data before implementation — can't calculate savings
    if before_count == 0:
        return 0

    # Query cost for 7 days after implementation
    after_query = f"""
    SELECT SUM(total_cost_cents) as total_cost, COUNT(*) as request_count
    FROM llm_requests
    WHERE {filter_clause}
      AND timestamp >= {{after_start:DateTime}}
      AND timestamp < {{after_end:DateTime}}
    """
    params_after = {**params, "after_start": after_start, "after_end": after_end}
    after_result = ch_client.query(after_query, parameters=params_after)

    after_cost = after_result.first_row[0] if after_result.row_count > 0 and after_result.first_row[0] else 0

    # Calculate daily savings and extrapolate to monthly
    daily_savings_cents = (before_cost - after_cost) / 7
    monthly_savings_cents = int(daily_savings_cents * 30)

    # Don't report negative savings (cost increased)
    return max(0, monthly_savings_cents)
