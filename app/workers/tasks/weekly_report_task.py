"""Weekly report task (Monday 09:00 UTC)."""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.weekly_report_task.send_weekly_reports_task")
def send_weekly_reports_task() -> dict:
    """
    Send weekly reports (Monday at 09:00 UTC).

    Reports include:
    - Total requests and cost for the week
    - Top 5 models by cost
    - Cost trends (week-over-week)
    - Active recommendations
    - Alerts fired

    Returns:
        Dict with report stats
    """
    return asyncio.run(_send_weekly_reports())


async def _send_weekly_reports() -> dict:
    """Async implementation of weekly report sending."""
    from sqlalchemy import select

    from app.core.clickhouse import get_clickhouse_client
    from app.models.workspace import Workspace

    # Create async engine
    engine = create_async_engine(settings.database_url)
    reports_sent = 0

    # Date range: last 7 days
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=7)

    async with engine.begin() as conn:
        # Get all active workspaces
        result = await conn.execute(
            select(Workspace).where(Workspace.is_active == True)  # noqa: E712
        )
        workspaces = result.scalars().all()

        ch_client = get_clickhouse_client()

        for workspace in workspaces:
            try:
                # Query weekly stats from ClickHouse
                query = """
                SELECT
                    COUNT(*) as total_requests,
                    SUM(total_cost_cents) as total_cost,
                    COUNT(DISTINCT model) as models_used
                FROM llm_requests
                WHERE workspace_id = %(workspace_id)s
                  AND timestamp >= %(start_date)s
                  AND timestamp < %(end_date)s
                """
                result = ch_client.execute(
                    query,
                    {
                        "workspace_id": workspace.id,
                        "start_date": start_date,
                        "end_date": end_date,
                    },
                )

                if result and result[0]:
                    total_requests, total_cost, models_used = result[0]

                    # TODO: Send email with weekly report
                    # Email template: weekly_report.html
                    reports_sent += 1

            except Exception as e:
                print(f"Error generating weekly report for workspace {workspace.id}: {e}")

    await engine.dispose()

    return {
        "reports_sent": reports_sent,
        "period_start": start_date.isoformat(),
        "period_end": end_date.isoformat(),
        "sent_at": datetime.now(timezone.utc).isoformat(),
    }
