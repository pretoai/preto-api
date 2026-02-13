"""Daily summary alert task (every hour)."""

import asyncio
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.core.constants import AlertType
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.alert_daily_task.check_daily_summary_alerts_task")
def check_daily_summary_alerts_task() -> dict:
    """
    Check daily summary alerts (every hour).

    Sends daily summary at configured time (typically 09:00 in workspace timezone).

    Returns:
        Dict with evaluation stats
    """
    return asyncio.run(_check_daily_summary_alerts())


async def _check_daily_summary_alerts() -> dict:
    """Async implementation of daily summary alert checking."""
    from sqlalchemy import select

    from app.models.alert_rule import AlertRule
    from app.services.alert_engine import AlertEngine

    # Create async engine
    engine = create_async_engine(settings.database_url)
    alerts_sent = 0

    async with engine.begin() as conn:
        # Get all active daily summary alert rules
        result = await conn.execute(
            select(AlertRule).where(
                AlertRule.type == AlertType.DAILY_SUMMARY.value,
                AlertRule.is_active == True,  # noqa: E712
            )
        )
        rules = result.scalars().all()

        for rule in rules:
            try:
                # Check if it's time to send (based on workspace timezone + send_time)
                # For simplicity, send if current hour matches configured hour
                alert_engine = AlertEngine(conn)

                event_data = await alert_engine.evaluate_daily_summary_alert(
                    workspace_id=rule.workspace_id,
                    threshold_config=rule.threshold_config,
                )

                if event_data:
                    from app.repositories.alert_repo import AlertRepository

                    alert_repo = AlertRepository(conn)
                    await alert_repo.create_event(
                        workspace_id=rule.workspace_id,
                        alert_rule_id=rule.id,
                        **event_data,
                    )
                    alerts_sent += 1

            except Exception as e:
                print(f"Error evaluating daily summary alert rule {rule.id}: {e}")

    await engine.dispose()

    return {
        "rules_evaluated": len(rules),
        "alerts_sent": alerts_sent,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }
