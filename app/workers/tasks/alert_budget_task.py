"""Budget alert task (every 5 minutes)."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.core.constants import AlertType
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.alert_budget_task.check_budget_alerts_task")
def check_budget_alerts_task() -> dict:
    """
    Check budget threshold alerts (every 5 minutes).

    Evaluates workspace-level budget alerts and creates alert events
    when thresholds are exceeded.

    Returns:
        Dict with evaluation stats
    """
    return asyncio.run(_check_budget_alerts())


async def _check_budget_alerts() -> dict:
    """Async implementation of budget alert checking."""
    from sqlalchemy import select

    from app.models.alert_rule import AlertRule
    from app.services.alert_engine import AlertEngine

    # Create async engine
    engine = create_async_engine(settings.database_url)
    alerts_fired = 0

    async with engine.begin() as conn:
        # Get all active budget threshold alert rules
        result = await conn.execute(
            select(AlertRule).where(
                AlertRule.type == AlertType.BUDGET_THRESHOLD.value,
                AlertRule.is_active == True,  # noqa: E712
            )
        )
        rules = result.scalars().all()

        for rule in rules:
            try:
                # Create alert engine
                alert_engine = AlertEngine(conn)

                # Evaluate rule
                event_data = await alert_engine.evaluate_budget_threshold_alert(
                    workspace_id=rule.workspace_id,
                    threshold_config=rule.threshold_config,
                )

                if event_data:
                    # Create alert event
                    from app.repositories.alert_repo import AlertRepository

                    alert_repo = AlertRepository(conn)
                    await alert_repo.create_event(
                        workspace_id=rule.workspace_id,
                        alert_rule_id=rule.id,
                        **event_data,
                    )
                    alerts_fired += 1

                    # Dispatch notifications to configured channels
                    from app.workers.tasks.dispatch_notification_task import (
                        dispatch_notification_task,
                    )

                    dispatch_notification_task.delay(rule.id, event_data)

            except Exception as e:
                print(f"Error evaluating alert rule {rule.id}: {e}")

    await engine.dispose()

    return {
        "rules_evaluated": len(rules),
        "alerts_fired": alerts_fired,
        "evaluated_at": datetime.now(UTC).isoformat(),
    }
