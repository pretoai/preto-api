"""Budget alert task (every 5 minutes)."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

from app.config import settings
from app.core.constants import AlertType
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.workers.tasks.alert_budget_task.check_budget_alerts_task",
    soft_time_limit=60,
    time_limit=90,
    autoretry_for=(TimeoutError, OSError),
    retry_backoff=5,
    retry_kwargs={"max_retries": 2},
)
def check_budget_alerts_task() -> dict:
    """
    Check budget threshold alerts (every 5 minutes).

    Evaluates workspace-level budget alerts and creates alert events
    when thresholds are exceeded.

    Returns:
        Dict with evaluation stats
    """
    return asyncio.run(_check_budget_alerts())


async def _get_pagerduty_key(workspace_id: int) -> str | None:
    """Read pagerduty_integration_key from the workspace integrations config in Redis."""
    import redis.asyncio as aioredis

    r = aioredis.from_url(settings.redis_url, decode_responses=True)
    try:
        raw = await r.get(f"ws:{workspace_id}:integrations_config")
        if not raw:
            return None
        config = json.loads(raw)
        return config.get("pagerduty_integration_key") or None
    except Exception:
        return None
    finally:
        await r.aclose()


async def _check_budget_alerts() -> dict:
    """Async implementation of budget alert checking."""
    from sqlalchemy import and_, select

    from app.models.alert_event import AlertEvent
    from app.models.alert_rule import AlertRule
    from app.services.alert_engine import AlertEngine
    from app.services.integrations.pagerduty import resolve_incident, trigger_incident
    from app.workers.db import worker_session

    alerts_fired = 0
    resolved = 0

    async with worker_session() as db:
        # Get all active budget threshold alert rules
        result = await db.execute(
            select(AlertRule).where(
                AlertRule.type == AlertType.BUDGET_THRESHOLD.value,
                AlertRule.is_active == True,  # noqa: E712
            )
        )
        rules = result.scalars().all()

        two_hours_ago = datetime.now(UTC) - timedelta(hours=2)

        for rule in rules:
            try:
                # Create alert engine
                alert_engine = AlertEngine(db)

                # Evaluate rule
                event_data = await alert_engine.evaluate_budget_threshold_alert(
                    workspace_id=rule.workspace_id,
                    threshold_config=rule.threshold_config,
                )

                if event_data:
                    # Create alert event
                    from app.repositories.alert_repo import AlertRepository

                    alert_repo = AlertRepository(db)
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

                    # Trigger PagerDuty incident if configured
                    pd_key = await _get_pagerduty_key(rule.workspace_id)
                    if pd_key:
                        try:
                            await trigger_incident(
                                routing_key=pd_key,
                                alert_event=event_data,
                                dedup_key=f"preto-budget-{rule.id}",
                            )
                        except Exception as e:
                            logger.warning("PagerDuty trigger failed for rule %s: %s", rule.id, e)

                else:
                    # Alert did not fire — resolve PagerDuty incident if one was recently triggered
                    recent_event = await db.execute(
                        select(AlertEvent).where(
                            and_(
                                AlertEvent.alert_rule_id == rule.id,
                                AlertEvent.created_at >= two_hours_ago,
                            )
                        ).limit(1)
                    )
                    if recent_event.scalars().first() is not None:
                        pd_key = await _get_pagerduty_key(rule.workspace_id)
                        if pd_key:
                            try:
                                await resolve_incident(
                                    routing_key=pd_key,
                                    dedup_key=f"preto-budget-{rule.id}",
                                )
                                resolved += 1
                            except Exception as e:
                                logger.warning(
                                    "PagerDuty resolve failed for rule %s: %s", rule.id, e
                                )

            except ValueError as e:
                logger.warning(
                    "Skipping alert rule %s (bad config): %s", rule.id, e
                )
            except Exception as e:
                logger.error("Error evaluating alert rule %s: %s", rule.id, e)

        await db.commit()

    return {
        "rules_evaluated": len(rules),
        "alerts_fired": alerts_fired,
        "pd_resolved": resolved,
        "evaluated_at": datetime.now(UTC).isoformat(),
    }
