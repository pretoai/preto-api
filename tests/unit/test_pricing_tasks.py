"""Unit tests for app/workers/pricing_tasks.py."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sync_litellm_success() -> None:
    """_sync_litellm returns a dict with log fields."""
    mock_log = MagicMock()
    mock_log.id = 1
    mock_log.status = "success"
    mock_log.models_added = 5
    mock_log.models_updated = 3
    mock_log.models_unchanged = 100
    mock_log.finished_at = datetime(2026, 3, 1, tzinfo=timezone.utc)

    mock_service = MagicMock()
    mock_service.sync_from_litellm = AsyncMock(return_value=mock_log)

    mock_db = AsyncMock()
    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.workers.db.worker_session", return_value=mock_session_cm),
        patch("app.services.pricing_sync.PricingSyncService", return_value=mock_service),
        patch("app.repositories.pricing_registry_repo.PricingRegistryRepo"),
    ):
        from app.workers.pricing_tasks import _sync_litellm
        result = await _sync_litellm()

    assert result["status"] == "success"
    assert result["log_id"] == 1
    assert result["models_added"] == 5
    assert "finished_at" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sync_litellm_no_finished_at() -> None:
    """finished_at=None is handled gracefully."""
    mock_log = MagicMock()
    mock_log.id = 2
    mock_log.status = "error"
    mock_log.models_added = 0
    mock_log.models_updated = 0
    mock_log.models_unchanged = 0
    mock_log.finished_at = None

    mock_service = MagicMock()
    mock_service.sync_from_litellm = AsyncMock(return_value=mock_log)

    mock_db = AsyncMock()
    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.workers.db.worker_session", return_value=mock_session_cm),
        patch("app.services.pricing_sync.PricingSyncService", return_value=mock_service),
        patch("app.repositories.pricing_registry_repo.PricingRegistryRepo"),
    ):
        from app.workers.pricing_tasks import _sync_litellm
        result = await _sync_litellm()

    assert result["finished_at"] is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_validate_openrouter_success() -> None:
    """_validate_openrouter returns a dict with log fields."""
    mock_log = MagicMock()
    mock_log.id = 3
    mock_log.status = "success"
    mock_log.error_message = None
    mock_log.finished_at = datetime(2026, 3, 1, tzinfo=timezone.utc)

    mock_service = MagicMock()
    mock_service.validate_against_openrouter = AsyncMock(return_value=mock_log)

    mock_db = AsyncMock()
    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.workers.db.worker_session", return_value=mock_session_cm),
        patch("app.services.pricing_sync.PricingSyncService", return_value=mock_service),
        patch("app.repositories.pricing_registry_repo.PricingRegistryRepo"),
    ):
        from app.workers.pricing_tasks import _validate_openrouter
        result = await _validate_openrouter()

    assert result["log_id"] == 3
    assert result["status"] == "success"
    assert result["error_message"] is None
    assert "finished_at" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_validate_openrouter_no_finished_at() -> None:
    """finished_at=None handled gracefully."""
    mock_log = MagicMock()
    mock_log.id = 4
    mock_log.status = "error"
    mock_log.error_message = "timeout"
    mock_log.finished_at = None

    mock_service = MagicMock()
    mock_service.validate_against_openrouter = AsyncMock(return_value=mock_log)

    mock_db = AsyncMock()
    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.workers.db.worker_session", return_value=mock_session_cm),
        patch("app.services.pricing_sync.PricingSyncService", return_value=mock_service),
        patch("app.repositories.pricing_registry_repo.PricingRegistryRepo"),
    ):
        from app.workers.pricing_tasks import _validate_openrouter
        result = await _validate_openrouter()

    assert result["finished_at"] is None
    assert result["error_message"] == "timeout"
