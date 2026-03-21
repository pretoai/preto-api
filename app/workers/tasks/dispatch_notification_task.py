"""Dispatch notification task for alert events."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.workers.celery_app import celery_app


@celery_app.task(
    name="app.workers.tasks.dispatch_notification_task.dispatch_notification_task",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def dispatch_notification_task(self, alert_rule_id: int, alert_event_data: dict) -> dict:
    """
    Dispatch notifications for an alert event to all configured channels.

    Args:
        alert_rule_id: ID of the alert rule that fired
        alert_event_data: Alert event data dict

    Returns:
        Dict with dispatch results per channel
    """
    return asyncio.run(_dispatch_notification(alert_rule_id, alert_event_data))


async def _dispatch_notification(alert_rule_id: int, alert_event_data: dict) -> dict:
    """Async implementation of notification dispatch."""
    from app.models.alert_rule import AlertRule
    from app.services.notification_dispatcher import NotificationDispatcher

    engine = create_async_engine(settings.database_url)

    try:
        async with engine.begin() as conn:
            result = await conn.execute(
                select(AlertRule).where(AlertRule.id == alert_rule_id)
            )
            rule = result.scalars().first()

            if rule is None:
                return {
                    "error": f"Alert rule {alert_rule_id} not found",
                    "dispatched_at": datetime.now(UTC).isoformat(),
                }

            if not rule.is_active:
                return {
                    "skipped": True,
                    "reason": "Alert rule is inactive",
                    "dispatched_at": datetime.now(UTC).isoformat(),
                }

            dispatcher = NotificationDispatcher()
            results = await dispatcher.dispatch(rule, alert_event_data)

            return {
                "alert_rule_id": alert_rule_id,
                "results": results,
                "dispatched_at": datetime.now(UTC).isoformat(),
            }
    finally:
        await engine.dispose()
