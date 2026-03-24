"""Forecast accuracy backfill task — runs nightly at 04:30 UTC.

For each cost_forecast row where forecast_date <= yesterday and actual_usd is NULL,
fetches actual spend from ClickHouse, updates actual_usd and error_pct.
Logs a warning (BR-NEW-31) if any workspace's 7-day average error exceeds 30%.
"""

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.forecast_accuracy_task.forecast_accuracy_task")
def forecast_accuracy_task() -> dict:
    """Backfill actual_usd and error_pct on past cost_forecast rows."""
    return asyncio.run(_backfill_accuracy())


async def _backfill_accuracy() -> dict:
    """Async implementation."""
    from sqlalchemy import select, update
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.clickhouse import get_clickhouse_client
    from app.models.cost_forecast import CostForecast

    yesterday = date.today() - timedelta(days=1)
    updated = 0
    high_error_workspaces: list[int] = []

    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        ch = get_clickhouse_client()

        async with async_session() as db:
            # Fetch all unfilled past forecast rows
            result = await db.execute(
                select(CostForecast).where(
                    CostForecast.forecast_date <= yesterday,
                    CostForecast.actual_usd.is_(None),
                )
            )
            rows = result.scalars().all()

            if not rows:
                return {"updated": 0, "run_at": datetime.now(UTC).isoformat()}

            # Group by workspace so we batch ClickHouse queries per workspace
            by_workspace: dict[int, list[CostForecast]] = {}
            for row in rows:
                by_workspace.setdefault(row.workspace_id, []).append(row)

            for ws_id, forecast_rows in by_workspace.items():
                # Collect unique dates needed
                needed_dates = list({r.forecast_date for r in forecast_rows})

                # Fetch actuals from ClickHouse in one query
                date_strs = ", ".join(f"'{d}'" for d in needed_dates)
                try:
                    ch_result = ch.query(
                        f"""
                        SELECT toDate(created_at) AS day, sum(cost_usd) AS total
                        FROM llm_requests
                        WHERE workspace_id = {{ws_id:Int32}}
                          AND toDate(created_at) IN ({date_strs})
                        GROUP BY day
                        """,
                        parameters={"ws_id": ws_id},
                    )
                    actuals: dict[date, float] = {
                        row[0]: float(row[1]) for row in ch_result.result_rows
                    }
                except Exception as e:
                    logger.warning("ClickHouse query failed for workspace %s: %s", ws_id, e)
                    continue

                # Update each forecast row
                errors_7d: list[float] = []
                seven_days_ago = yesterday - timedelta(days=7)

                for fc in forecast_rows:
                    actual = actuals.get(fc.forecast_date, 0.0)
                    fc.actual_usd = actual
                    if actual > 0:
                        fc.error_pct = abs(fc.predicted_usd - actual) / actual * 100
                        if fc.forecast_date >= seven_days_ago:
                            errors_7d.append(fc.error_pct)
                    else:
                        fc.error_pct = None
                    updated += 1

                # BR-NEW-31: flag if 7-day average error > 30%
                if errors_7d:
                    avg_error = sum(errors_7d) / len(errors_7d)
                    if avg_error > 30:
                        high_error_workspaces.append(ws_id)
                        logger.warning(
                            "Forecast accuracy degraded for workspace %s: 7-day avg error %.1f%% > 30%%",
                            ws_id,
                            avg_error,
                        )

            await db.commit()

    finally:
        await engine.dispose()

    return {
        "updated": updated,
        "high_error_workspaces": high_error_workspaces,
        "run_at": datetime.now(UTC).isoformat(),
    }
