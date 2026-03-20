"""ML training and forecast generation tasks."""

import asyncio
from datetime import UTC, datetime

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.ml_tasks.train_forecaster_task")
def train_forecaster_task(workspace_id: int) -> dict:
    """Train cost forecaster for a workspace. Run weekly."""
    return asyncio.run(_train_forecaster(workspace_id))


async def _train_forecaster(workspace_id: int) -> dict:
    """Async implementation."""
    from app.services.ml.forecaster import CostForecaster, InsufficientDataError, get_workspace_cost_history
    from app.services.ml.storage import ModelStorage

    try:
        history = await get_workspace_cost_history(workspace_id, days=90)

        forecaster = CostForecaster()
        metrics = forecaster.train(history)

        # Save model artifact
        storage = ModelStorage()
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as f:
            forecaster.save(f.name)
            storage.save_artifact(f"forecaster_ws_{workspace_id}", "latest", f.name)

        return {
            "workspace_id": workspace_id,
            "metrics": metrics,
            "trained_at": datetime.now(UTC).isoformat(),
        }
    except InsufficientDataError as e:
        return {"workspace_id": workspace_id, "error": str(e)}
