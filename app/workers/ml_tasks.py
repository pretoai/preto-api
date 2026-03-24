"""ML training and forecast generation tasks."""

import asyncio
from datetime import UTC, date, datetime

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.ml_tasks.dispatch_forecast_task")
def dispatch_forecast_task() -> dict:
    """Dispatch forecast training for all active workspaces. Runs daily at 05:30 UTC."""
    return asyncio.run(_dispatch_forecast())


async def _dispatch_forecast() -> dict:
    """Queue train_forecaster_task for every workspace."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import settings
    from app.models.workspace import Workspace

    engine = create_async_engine(settings.database_url, echo=False)
    dispatched = 0
    async with engine.connect() as conn:
        result = await conn.execute(select(Workspace.id))
        workspace_ids = [row[0] for row in result.all()]
    await engine.dispose()

    for ws_id in workspace_ids:
        train_forecaster_task.delay(ws_id)
        dispatched += 1

    return {"dispatched": dispatched, "dispatched_at": datetime.now(UTC).isoformat()}


@celery_app.task(name="app.workers.ml_tasks.train_forecaster_task")
def train_forecaster_task(workspace_id: int) -> dict:
    """Train cost forecaster for a workspace. Run daily via dispatch_forecast_task."""
    return asyncio.run(_train_forecaster(workspace_id))


async def _train_forecaster(workspace_id: int) -> dict:
    """Async implementation."""
    import tempfile

    import sqlalchemy as sa
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import settings
    from app.models.cost_forecast import CostForecast
    from app.services.ml.forecaster import CostForecaster, InsufficientDataError, get_workspace_cost_history
    from app.services.ml.storage import ModelStorage

    try:
        history = await get_workspace_cost_history(workspace_id, days=90)

        forecaster = CostForecaster()
        metrics = forecaster.train(history)

        # Generate 30-day forecast
        forecast = forecaster.predict(history)

        # Save model artifact
        storage = ModelStorage()
        with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as f:
            forecaster.save(f.name)
            storage.save_artifact(f"forecaster_ws_{workspace_id}", "latest", f.name)

        # Persist forecast rows to cost_forecasts table (idempotent via ON CONFLICT DO NOTHING)
        now = datetime.now(UTC)
        rows = [
            {
                "workspace_id": workspace_id,
                "generated_at": now,
                "forecast_date": date.fromisoformat(d),
                "predicted_usd": p,
                "lower_usd": l,
                "upper_usd": u,
            }
            for d, p, l, u in zip(
                forecast["dates"], forecast["point"], forecast["lower"], forecast["upper"]
            )
        ]
        if rows:
            engine = create_async_engine(settings.database_url, echo=False)
            try:
                async with engine.begin() as conn:
                    stmt = pg_insert(CostForecast).values(rows).on_conflict_do_nothing(
                        constraint="uq_cost_forecast_ws_generated_date"
                    )
                    await conn.execute(stmt)
            finally:
                await engine.dispose()

        return {
            "workspace_id": workspace_id,
            "metrics": metrics,
            "forecast_rows": len(rows),
            "trained_at": now.isoformat(),
        }
    except InsufficientDataError as e:
        return {"workspace_id": workspace_id, "error": str(e)}
