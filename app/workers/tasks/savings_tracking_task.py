"""Savings tracking task for implemented recommendations (nightly)."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.core.clickhouse import get_clickhouse_client
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.savings_tracking_task.track_recommendation_savings_task")
def track_recommendation_savings_task() -> dict:
    """
    Track actual savings from implemented recommendations (nightly at 04:00 UTC).

    Compares cost before and after implementation using real ClickHouse data.

    Returns:
        Dict with tracking stats
    """
    return asyncio.run(_track_recommendation_savings())


async def _track_recommendation_savings() -> dict:
    """Async implementation of savings tracking."""
    from sqlalchemy import select

    from app.models.recommendation import Recommendation

    engine = create_async_engine(settings.database_url)
    tracked_count = 0
    skipped_count = 0

    async with engine.begin() as conn:
        # Get implemented recommendations not yet tracked
        result = await conn.execute(
            select(Recommendation).where(
                Recommendation.status == "implemented",
                Recommendation.actual_savings_cents_monthly.is_(None),
                Recommendation.implemented_at.isnot(None),
            )
        )
        recommendations = result.scalars().all()

        for rec in recommendations:
            try:
                actual_savings = await _calculate_actual_savings(rec)

                if actual_savings is None:
                    skipped_count += 1
                    continue

                # Update recommendation with actual savings
                await conn.execute(
                    update(Recommendation)
                    .where(Recommendation.id == rec.id)
                    .values(
                        actual_savings_cents_monthly=actual_savings,
                        savings_calculated_at=datetime.now(UTC),
                    )
                )
                tracked_count += 1

            except Exception as e:
                print(f"Error tracking savings for recommendation {rec.id}: {e}")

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
