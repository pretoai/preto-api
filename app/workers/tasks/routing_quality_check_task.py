"""Routing quality circuit breaker - runs hourly."""

import asyncio
from datetime import datetime

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.routing_quality_check_task.check_routing_quality_task")
def check_routing_quality_task() -> dict:
    """Check routing quality and pause if error rate is significantly higher."""
    return asyncio.run(_check_routing_quality())


async def _check_routing_quality() -> dict:
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy import select

    from app.config import settings
    from app.core.clickhouse import execute_query
    from app.models.routing import RoutingConfig

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    paused_count = 0
    checked_count = 0

    async with async_session() as db:
        # Get all enabled, non-dry-run routing configs
        result = await db.execute(
            select(RoutingConfig).where(
                RoutingConfig.enabled == True,  # noqa: E712
                RoutingConfig.dry_run == False,  # noqa: E712
                RoutingConfig.dry_run_override == False,  # noqa: E712
                RoutingConfig.paused_reason == None,  # noqa: E711
            )
        )
        configs = result.scalars().all()

        for config in configs:
            checked_count += 1
            workspace_id = config.workspace_id

            # Query error rates from ClickHouse
            query = """
            SELECT
                countIf(status >= 400 AND routing_applied = true) as routed_errors,
                countIf(routing_applied = true) as routed_total,
                countIf(status >= 400 AND routing_applied = false) as baseline_errors,
                countIf(routing_applied = false) as baseline_total
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND timestamp > now() - INTERVAL 24 HOUR
            """

            try:
                ch_result = execute_query(query, {"workspace_id": workspace_id})
                if ch_result.row_count == 0:
                    continue

                row = ch_result.first_row
                routed_errors, routed_total, baseline_errors, baseline_total = row

                # Only evaluate with sufficient samples (>=50 each)
                if routed_total < 50 or baseline_total < 50:
                    continue

                routed_error_rate = routed_errors / routed_total
                baseline_error_rate = baseline_errors / baseline_total if baseline_total > 0 else 0

                # Circuit breaker: routed error rate > 2x baseline
                if baseline_error_rate > 0 and routed_error_rate > 2 * baseline_error_rate:
                    config.enabled = False
                    config.paused_reason = "quality_degradation"
                    await db.commit()
                    paused_count += 1

            except Exception:
                pass  # ClickHouse unavailable - skip

    await engine.dispose()

    return {
        "checked": checked_count,
        "paused": paused_count,
        "evaluated_at": datetime.utcnow().isoformat(),
    }
