"""Unit tests for app/workers/tasks/savings_tracking_task.py."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.unit
@pytest.mark.asyncio
async def test_track_recommendation_savings_lock_skipped() -> None:
    """When the distributed lock cannot be acquired, returns skipped status."""
    with patch("app.core.redis.acquire_lock", new=AsyncMock(return_value=False)):
        from app.workers.tasks.savings_tracking_task import _track_recommendation_savings
        result = await _track_recommendation_savings()

    assert result["status"] == "skipped"
    assert "another instance is running" in result["reason"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_track_recommendation_savings_no_recs() -> None:
    """Lock acquired but no recommendations found → returns 0 tracked."""
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.commit = AsyncMock()

    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.core.redis.acquire_lock", new=AsyncMock(return_value=True)),
        patch("app.core.redis.release_lock", new=AsyncMock()),
        patch("app.workers.tasks.savings_tracking_task.worker_session", return_value=mock_session_cm),
    ):
        from app.workers.tasks.savings_tracking_task import _track_recommendation_savings
        result = await _track_recommendation_savings()

    assert result["recommendations_tracked"] == 0
    assert result["recommendations_skipped"] == 0
    assert "processed_at" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_track_recommendation_savings_with_recs() -> None:
    """Recommendations with calculable savings → tracked_count incremented."""
    mock_rec = MagicMock()
    mock_rec.id = 1
    mock_rec.actual_savings_cents_monthly = None
    mock_rec.savings_calculated_at = None

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_rec]

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.commit = AsyncMock()

    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.core.redis.acquire_lock", new=AsyncMock(return_value=True)),
        patch("app.core.redis.release_lock", new=AsyncMock()),
        patch("app.workers.tasks.savings_tracking_task.worker_session", return_value=mock_session_cm),
        patch(
            "app.workers.tasks.savings_tracking_task._calculate_actual_savings",
            new=AsyncMock(return_value=500),
        ),
    ):
        from app.workers.tasks.savings_tracking_task import _track_recommendation_savings
        result = await _track_recommendation_savings()

    assert result["recommendations_tracked"] == 1
    assert mock_rec.actual_savings_cents_monthly == 500


@pytest.mark.unit
@pytest.mark.asyncio
async def test_track_recommendation_savings_rec_skipped_none() -> None:
    """_calculate_actual_savings returns None → skipped_count incremented."""
    mock_rec = MagicMock()
    mock_rec.id = 2

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_rec]

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.commit = AsyncMock()

    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.core.redis.acquire_lock", new=AsyncMock(return_value=True)),
        patch("app.core.redis.release_lock", new=AsyncMock()),
        patch("app.workers.tasks.savings_tracking_task.worker_session", return_value=mock_session_cm),
        patch(
            "app.workers.tasks.savings_tracking_task._calculate_actual_savings",
            new=AsyncMock(return_value=None),
        ),
    ):
        from app.workers.tasks.savings_tracking_task import _track_recommendation_savings
        result = await _track_recommendation_savings()

    assert result["recommendations_skipped"] == 1
    assert result["recommendations_tracked"] == 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_calculate_actual_savings_no_implemented_at() -> None:
    """rec.implemented_at is falsy → returns None immediately."""
    from app.workers.tasks.savings_tracking_task import _calculate_actual_savings

    mock_rec = MagicMock()
    mock_rec.implemented_at = None

    result = await _calculate_actual_savings(mock_rec)
    assert result is None
