"""
Worker tests for Celery recommendation task and RecommendationEngine.

Tests call _detect_recommendations() directly (skipping Celery broker).
ClickHouse client and DB engine are mocked.
"""

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession


def make_ch_result(rows: list, row_count: int | None = None) -> MagicMock:
    result = MagicMock()
    result.result_rows = rows
    result.row_count = row_count if row_count is not None else len(rows)
    return result


def make_empty_ch_result() -> MagicMock:
    return make_ch_result([], row_count=0)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_generate_recommendations_returns_list(db_session: AsyncSession) -> None:
    """generate_recommendations returns a list (may be empty)."""
    from app.services.recommendation_engine import RecommendationEngine

    engine = RecommendationEngine()
    with patch("app.services.recommendation_engine.execute_query") as mock_exec:
        mock_exec.return_value = make_empty_ch_result()
        result = await engine.generate_recommendations(workspace_id=1, lookback_days=7)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_generate_recommendations_empty_data(db_session: AsyncSession) -> None:
    """generate_recommendations returns [] when ClickHouse has no rows."""
    from app.services.recommendation_engine import RecommendationEngine

    engine = RecommendationEngine()
    with patch("app.services.recommendation_engine.execute_query") as mock_exec:
        mock_exec.return_value = make_empty_ch_result()
        result = await engine.generate_recommendations(workspace_id=99, lookback_days=7)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_duplicate_caching_fires(db_session: AsyncSession) -> None:
    """Caching recommendation created when repeated prompts exceed threshold."""
    from app.services.recommendation_engine import RecommendationEngine

    engine = RecommendationEngine()
    today = date.today()
    start = today - timedelta(days=7)
    mock_rows = [["hash_aaa", 12, 2400], ["hash_bbb", 8, 1600], ["hash_ccc", 7, 1400]]

    with patch("app.services.recommendation_engine.execute_query") as mock_exec:
        mock_exec.return_value = make_ch_result(mock_rows, row_count=3)
        result = await engine.detect_duplicate_caching(
            workspace_id=1, start_date=start, end_date=today, lookback_days=7
        )

    assert len(result) == 1
    assert result[0]["type"] == "duplicate_caching"
    assert result[0]["estimated_savings_cents_monthly"] > 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_duplicate_caching_no_fire(db_session: AsyncSession) -> None:
    from app.services.recommendation_engine import RecommendationEngine

    engine = RecommendationEngine()
    today = date.today()
    start = today - timedelta(days=7)
    with patch("app.services.recommendation_engine.execute_query") as mock_exec:
        mock_exec.return_value = make_empty_ch_result()
        result = await engine.detect_duplicate_caching(
            workspace_id=1, start_date=start, end_date=today, lookback_days=7
        )
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_rate_limit_waste_fires(db_session: AsyncSession) -> None:
    """Rate-limit waste recommendation fires when 429 errors >= 10."""
    from app.services.recommendation_engine import RecommendationEngine

    engine = RecommendationEngine()
    today = date.today()
    start = today - timedelta(days=7)
    with patch("app.services.recommendation_engine.execute_query") as mock_exec:
        mock_exec.return_value = make_ch_result([["openai", 140]], row_count=1)
        result = await engine.detect_rate_limit_waste(
            workspace_id=1, start_date=start, end_date=today, lookback_days=7
        )

    assert len(result) == 1
    assert result[0]["type"] == "rate_limit_waste"
    assert result[0]["evidence"]["total_429s"] == 140


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_rate_limit_waste_no_fire(db_session: AsyncSession) -> None:
    from app.services.recommendation_engine import RecommendationEngine

    engine = RecommendationEngine()
    today = date.today()
    start = today - timedelta(days=7)
    with patch("app.services.recommendation_engine.execute_query") as mock_exec:
        mock_exec.return_value = make_empty_ch_result()
        result = await engine.detect_rate_limit_waste(
            workspace_id=1, start_date=start, end_date=today, lookback_days=7
        )
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_recommendations_task_function() -> None:
    """_detect_recommendations processes active workspaces and returns stats.

    RecommendationEngine is lazily imported inside the function, so patch at source.
    create_async_engine is module-level, patch directly on the task module.
    """
    from app.workers.tasks.recommendation_task import _detect_recommendations

    mock_workspace = MagicMock()
    mock_workspace.id = 1
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_workspace]
    mock_conn = AsyncMock()
    mock_conn.execute = AsyncMock(return_value=mock_result)
    mock_engine = MagicMock()
    mock_engine.begin.return_value.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_engine.begin.return_value.__aexit__ = AsyncMock(return_value=None)
    mock_engine.dispose = AsyncMock()

    mock_rec = MagicMock()
    for m in ["detect_model_downgrade", "detect_caching_opportunity", "detect_prompt_optimization",
              "detect_token_waste", "detect_batch_processing", "detect_duplicate_caching",
              "detect_cheaper_embeddings", "detect_rate_limit_waste"]:
        setattr(mock_rec, m, AsyncMock(return_value=[]))

    with patch("app.workers.tasks.recommendation_task.create_async_engine", return_value=mock_engine), \
         patch("app.services.recommendation_engine.RecommendationEngine", return_value=mock_rec):
        result = await _detect_recommendations()

    assert isinstance(result, dict)
    assert result["workspaces_processed"] == 1
    assert "recommendations_created" in result
    assert "processed_at" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_recommendations_continues_on_error() -> None:
    """Task skips workspace if detection raises an exception."""
    from app.workers.tasks.recommendation_task import _detect_recommendations

    mock_workspace = MagicMock()
    mock_workspace.id = 42
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_workspace]
    mock_conn = AsyncMock()
    mock_conn.execute = AsyncMock(return_value=mock_result)
    mock_engine = MagicMock()
    mock_engine.begin.return_value.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_engine.begin.return_value.__aexit__ = AsyncMock(return_value=None)
    mock_engine.dispose = AsyncMock()

    mock_rec = MagicMock()
    for m in ["detect_model_downgrade", "detect_caching_opportunity", "detect_prompt_optimization",
              "detect_token_waste", "detect_batch_processing", "detect_duplicate_caching",
              "detect_cheaper_embeddings", "detect_rate_limit_waste"]:
        setattr(mock_rec, m, AsyncMock(side_effect=RuntimeError("ClickHouse unavailable")))

    with patch("app.workers.tasks.recommendation_task.create_async_engine", return_value=mock_engine), \
         patch("app.services.recommendation_engine.RecommendationEngine", return_value=mock_rec):
        result = await _detect_recommendations()

    assert result["workspaces_processed"] == 1
