"""
Worker tests for Celery alert tasks.

TC-WRK-ALT-001 through TC-WRK-ALT-008.

Uses SQLite in-memory DB + mocked ClickHouse client.
Celery tasks are called via their inner coroutine logic (mocked DB context).
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_mock_ch_result(row: list) -> MagicMock:
    """Create a mock ClickHouse query result with a single row."""
    result = MagicMock()
    result.row_count = 1
    result.first_row = row
    result.result_rows = [row]
    return result


# ---------------------------------------------------------------------------
# TC-WRK-ALT-001: Budget alert fires when spend >= threshold
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_budget_threshold_alert_fires(db_session: AsyncSession) -> None:
    """TC-WRK-ALT-001: Budget alert creates AlertEvent when spend ≥ threshold."""
    from app.services.alert_engine import AlertEngine

    engine = AlertEngine(db_session)

    with patch("app.services.alert_engine.get_clickhouse_client") as mock_ch_factory:
        mock_ch = MagicMock()
        # Current month spend = 10500 cents (exceeds 10000 budget)
        mock_ch.query.return_value = make_mock_ch_result([10500])
        mock_ch_factory.return_value = mock_ch

        result = await engine.evaluate_budget_threshold_alert(
            workspace_id=1,
            threshold_config={"budget_cents": 10000, "period": "monthly"},
        )

    # 10500 >= 10000 → fires
    assert result is not None
    assert result["type"] == "budget_threshold"
    assert result["event_data"]["actual_cost_cents"] == 10500
    assert result["event_data"]["budget_cents"] == 10000


# ---------------------------------------------------------------------------
# TC-WRK-ALT-002: Budget alert does NOT fire below threshold
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_budget_threshold_alert_no_fire_below_threshold(
    db_session: AsyncSession,
) -> None:
    """TC-WRK-ALT-002: Budget alert does not fire when spend < threshold."""
    from app.services.alert_engine import AlertEngine

    engine = AlertEngine(db_session)

    with patch("app.services.alert_engine.get_clickhouse_client") as mock_ch_factory:
        mock_ch = MagicMock()
        # Current month spend = 3000 cents (30% of 10000)
        mock_ch.query.return_value = make_mock_ch_result([3000])
        mock_ch_factory.return_value = mock_ch

        result = await engine.evaluate_budget_threshold_alert(
            workspace_id=1,
            threshold_config={"budget_cents": 10000, "period": "monthly"},
        )

    assert result is None


# ---------------------------------------------------------------------------
# TC-WRK-ALT-004: Model budget alert fires for specific model
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_model_budget_alert_fires(db_session: AsyncSession) -> None:
    """TC-WRK-ALT-004: Model budget alert fires when gpt-4 exceeds its budget."""
    from app.services.alert_engine import AlertEngine

    engine = AlertEngine(db_session)

    with patch("app.services.alert_engine.get_clickhouse_client") as mock_ch_factory:
        mock_ch = MagicMock()
        # gpt-4 spend = 6000 cents, budget = 5000 cents
        mock_ch.query.return_value = make_mock_ch_result([6000])
        mock_ch_factory.return_value = mock_ch

        result = await engine.evaluate_model_budget_alert(
            workspace_id=1,
            threshold_config={
                "model": "gpt-4",
                "budget_cents": 5000,
                "period": "monthly",
            },
        )

    assert result is not None
    assert result["type"] == "model_budget_threshold"
    assert result["event_data"]["model"] == "gpt-4"
    assert result["event_data"]["actual_cost_cents"] == 6000
    assert "gpt-4" in result["title"]


# ---------------------------------------------------------------------------
# TC-WRK-ALT-005: Cost spike alert detects spike
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cost_spike_alert_fires(db_session: AsyncSession) -> None:
    """TC-WRK-ALT-005: Cost spike alert fires when current cost >> baseline."""
    from app.services.alert_engine import AlertEngine

    engine = AlertEngine(db_session)

    with patch("app.services.alert_engine.get_clickhouse_client") as mock_ch_factory:
        mock_ch = MagicMock()
        # Baseline avg = 1000 cents/hour, current = 4000 cents (300% spike)
        avg_result = make_mock_ch_result([1000])
        current_result = make_mock_ch_result([4000])
        mock_ch.query.side_effect = [avg_result, current_result]
        mock_ch_factory.return_value = mock_ch

        result = await engine.evaluate_cost_spike_alert(
            workspace_id=1,
            threshold_config={"threshold_percentage": 100, "lookback_days": 7},
        )

    assert result is not None
    assert result["type"] == "cost_spike"
    assert result["event_data"]["spike_percentage"] == 300.0


# ---------------------------------------------------------------------------
# TC-WRK-ALT-006: Daily summary always generates a candidate
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_daily_summary_alert_generates(db_session: AsyncSession) -> None:
    """TC-WRK-ALT-006: Daily summary alert always returns an event candidate."""
    from app.services.alert_engine import AlertEngine

    engine = AlertEngine(db_session)

    with patch("app.services.alert_engine.get_clickhouse_client") as mock_ch_factory:
        mock_ch = MagicMock()
        # total_requests=500, total_cost=5000 cents, models=2, users=10
        mock_ch.query.return_value = make_mock_ch_result([500, 5000, 2, 10])
        mock_ch_factory.return_value = mock_ch

        result = await engine.evaluate_daily_summary_alert(
            workspace_id=1,
            threshold_config={"send_time": "09:00"},
        )

    assert result is not None
    assert result["type"] == "daily_summary"
    assert result["severity"] == "info"
    assert result["event_data"]["total_requests"] == 500
    assert result["event_data"]["total_cost_cents"] == 5000


# ---------------------------------------------------------------------------
# TC-WRK-ALT-007 / 008: Error rate alert
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_error_rate_alert_fires(db_session: AsyncSession) -> None:
    """TC-WRK-ALT-007 (part): Error rate alert fires when rate ≥ threshold."""
    from app.services.alert_engine import AlertEngine

    engine = AlertEngine(db_session)

    with patch("app.services.alert_engine.get_clickhouse_client") as mock_ch_factory:
        mock_ch = MagicMock()
        # 100 total requests, 15 errors = 15% error rate
        mock_ch.query.return_value = make_mock_ch_result([100, 15])
        mock_ch_factory.return_value = mock_ch

        result = await engine.evaluate_error_rate_alert(
            workspace_id=1,
            threshold_config={"threshold_percentage": 5.0, "lookback_minutes": 60},
        )

    assert result is not None
    assert result["type"] == "error_rate"
    assert result["event_data"]["error_rate"] == 15.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_error_rate_alert_no_fire(db_session: AsyncSession) -> None:
    """Error rate alert does NOT fire below threshold."""
    from app.services.alert_engine import AlertEngine

    engine = AlertEngine(db_session)

    with patch("app.services.alert_engine.get_clickhouse_client") as mock_ch_factory:
        mock_ch = MagicMock()
        # 100 total requests, 2 errors = 2% error rate (below 5% threshold)
        mock_ch.query.return_value = make_mock_ch_result([100, 2])
        mock_ch_factory.return_value = mock_ch

        result = await engine.evaluate_error_rate_alert(
            workspace_id=1,
            threshold_config={"threshold_percentage": 5.0, "lookback_minutes": 60},
        )

    assert result is None
