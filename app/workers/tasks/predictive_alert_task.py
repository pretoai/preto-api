"""Predictive budget alert task — runs daily at 06:00 UTC."""

import asyncio
from datetime import UTC, datetime

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.predictive_alert_task.predictive_alert_check_task")
def predictive_alert_check_task() -> dict:
    """
    Check if any workspace's 30-day forecast exceeds their monthly budget cap.

    Fires a 'predictive_budget' alert once per workspace per month when
    projected_monthly_spend > budget_cap.
    """
    return asyncio.run(_check_predictive_alerts())


async def _check_predictive_alerts() -> dict:
    """Async implementation."""
    import sqlalchemy as sa
    from sqlalchemy import and_, extract, func, select
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import settings
    from app.core.constants import AlertType
    from app.models.alert_event import AlertEvent
    from app.models.workspace import Workspace
    from app.services.ml.forecaster import CostForecaster, InsufficientDataError, get_workspace_cost_history

    engine = create_async_engine(settings.database_url)
    fired = 0
    now = datetime.now(UTC)

    async with engine.begin() as conn:
        # Get workspaces with a budget cap set
        result = await conn.execute(
            select(Workspace).where(
                Workspace.monthly_spend_cap.isnot(None),
                Workspace.monthly_spend_cap > 0,
            )
        )
        workspaces = result.scalars().all()

        for ws in workspaces:
            try:
                # Check if we already fired a predictive_budget alert this month
                existing = await conn.execute(
                    select(func.count()).where(
                        and_(
                            AlertEvent.workspace_id == ws.id,
                            AlertEvent.type == AlertType.PREDICTIVE_BUDGET.value,
                            extract("year", AlertEvent.created_at) == now.year,
                            extract("month", AlertEvent.created_at) == now.month,
                        )
                    )
                )
                if existing.scalar() > 0:
                    continue

                # Get forecast
                history = await get_workspace_cost_history(ws.id, days=90)
                forecaster = CostForecaster()
                forecaster.train(history)
                forecast = forecaster.predict(history)

                if not forecast["point"]:
                    continue

                projected_monthly = sum(forecast["point"])
                budget_cap = ws.monthly_spend_cap

                if projected_monthly > budget_cap:
                    await conn.execute(
                        sa.insert(AlertEvent).values(
                            workspace_id=ws.id,
                            type=AlertType.PREDICTIVE_BUDGET.value,
                            severity="warning",
                            title="Predictive Budget Alert",
                            message=(
                                f"Forecast: projected month-end spend ${projected_monthly:.2f} "
                                f"exceeds your ${budget_cap:.2f} monthly cap."
                            ),
                            event_data={
                                "projected_monthly_spend": projected_monthly,
                                "budget_cap": budget_cap,
                            },
                            channels_notified=[],
                            acknowledged=False,
                        )
                    )
                    fired += 1

            except (InsufficientDataError, Exception):
                continue

    return {"fired": fired, "checked_at": now.isoformat()}
