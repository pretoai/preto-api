"""Daily savings aggregation task - runs at 05:00 UTC."""

import asyncio
from datetime import datetime, timedelta

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.savings_aggregation_task.aggregate_savings_task")
def aggregate_savings_task() -> dict:
    """Aggregate daily savings from routing and recommendations."""
    return asyncio.run(_aggregate_savings())


async def _aggregate_savings() -> dict:
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy import select, and_

    from app.config import settings
    from app.core.clickhouse import execute_query
    from app.models.savings import DailySavings
    from app.models.routing import RoutingConfig

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    target_date = (datetime.utcnow() - timedelta(days=1)).date()
    processed = 0

    async with async_session() as db:
        # Get all workspaces with routing enabled
        result = await db.execute(
            select(RoutingConfig).where(RoutingConfig.enabled == True)  # noqa: E712
        )
        configs = result.scalars().all()

        for config in configs:
            workspace_id = config.workspace_id

            # Query routing savings from ClickHouse
            # Savings = cost difference when routing applied vs what the original model would have cost
            query = """
            SELECT
                sum(total_cost_cents) as actual_cost,
                count() as routed_requests
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND toDate(timestamp) = {target_date:Date}
              AND routing_applied = true
              AND status < 400
            """

            try:
                ch_result = execute_query(query, {
                    "workspace_id": workspace_id,
                    "target_date": target_date,
                })

                routing_savings_usd = 0.0
                if ch_result.row_count > 0 and ch_result.first_row[1] > 0:
                    # Rough estimate: routing saves ~60% on average for simple tasks
                    # This will be refined with actual model price comparison in a later iteration
                    actual_cost_cents = ch_result.first_row[0]
                    routing_savings_usd = (actual_cost_cents * 0.6) / 100.0

                # Upsert daily savings record
                existing = await db.execute(
                    select(DailySavings).where(
                        and_(
                            DailySavings.workspace_id == workspace_id,
                            DailySavings.savings_date == target_date,
                        )
                    )
                )
                savings = existing.scalar_one_or_none()

                if savings is None:
                    savings = DailySavings(
                        workspace_id=workspace_id,
                        savings_date=target_date,
                    )
                    db.add(savings)

                savings.routing_savings_usd = routing_savings_usd
                savings.total_savings_usd = (
                    savings.routing_savings_usd
                    + savings.caching_savings_usd
                    + savings.recommendation_savings_usd
                )
                processed += 1

            except Exception:
                pass  # ClickHouse unavailable - skip

        await db.commit()

    await engine.dispose()

    return {
        "target_date": target_date.isoformat(),
        "workspaces_processed": processed,
        "aggregated_at": datetime.utcnow().isoformat(),
    }
