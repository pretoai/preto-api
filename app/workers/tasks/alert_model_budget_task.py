"""Model-specific budget alert task (Gap #10 - every 5 minutes)."""

import asyncio
from datetime import UTC, datetime

from app.core.constants import AlertType
from app.workers.celery_app import celery_app


@celery_app.task(
    name="app.workers.tasks.alert_model_budget_task.check_model_budget_alerts_task",
    soft_time_limit=60,
    time_limit=90,
    autoretry_for=(TimeoutError, OSError),
    retry_kwargs={"max_retries": 2},
    retry_backoff=5,
)
def check_model_budget_alerts_task() -> dict:
    """
    Check model-specific budget alerts (Gap #10 - every 5 minutes).

    Evaluates per-model budget alerts (e.g., gpt-4 budget, claude-3-opus budget)
    and creates alert events when thresholds are exceeded.

    Returns:
        Dict with evaluation stats
    """
    return asyncio.run(_check_model_budget_alerts())


async def _check_model_budget_alerts() -> dict:
    """Async implementation of model budget alert checking."""
    from sqlalchemy import select

    from app.models.alert_rule import AlertRule
    from app.services.alert_engine import AlertEngine
    from app.workers.db import worker_session

    alerts_fired = 0

    async with worker_session() as db:
        # Get all active model budget alert rules (Gap #10)
        result = await db.execute(
            select(AlertRule).where(
                AlertRule.type == AlertType.MODEL_BUDGET_THRESHOLD.value,
                AlertRule.is_active == True,  # noqa: E712
            )
        )
        rules = result.scalars().all()

        for rule in rules:
            try:
                # Create alert engine
                alert_engine = AlertEngine(db)

                # Evaluate rule
                event_data = await alert_engine.evaluate_model_budget_alert(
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

            except Exception as e:
                print(f"Error evaluating model budget alert rule {rule.id}: {e}")

        await db.commit()

    return {
        "rules_evaluated": len(rules),
        "alerts_fired": alerts_fired,
        "evaluated_at": datetime.now(UTC).isoformat(),
    }
