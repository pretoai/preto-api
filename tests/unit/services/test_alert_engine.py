"""Unit tests for alert engine."""

from unittest.mock import MagicMock, patch

import pytest

from app.core.constants import AlertSeverity, AlertType
from app.services.alert_engine import AlertEngine


@pytest.fixture
def alert_engine(db_session):
    """Create alert engine instance."""
    return AlertEngine(db_session)


@pytest.fixture
def mock_clickhouse_client():
    """Mock ClickHouse client."""
    with patch("app.services.alert_engine.get_clickhouse_client") as mock:
        yield mock.return_value


class TestBudgetThresholdAlert:
    """Tests for budget threshold alert evaluation."""

    async def test_budget_exceeded(self, alert_engine, mock_clickhouse_client):
        """Test alert triggers when budget exceeded."""
        # Mock ClickHouse result: $150 spent with $100 budget
        mock_clickhouse_client.query.return_value.row_count = 1
        mock_clickhouse_client.query.return_value.first_row = [15000]  # 15000 cents

        threshold_config = {
            "budget_cents": 10000,
            "period": "monthly",
        }

        result = await alert_engine.evaluate_budget_threshold_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is not None
        assert result["type"] == AlertType.BUDGET_THRESHOLD.value
        assert result["severity"] == AlertSeverity.CRITICAL.value
        assert result["event_data"]["budget_cents"] == 10000
        assert result["event_data"]["actual_cost_cents"] == 15000
        assert result["event_data"]["percentage"] == 150.0

    async def test_budget_not_exceeded(self, alert_engine, mock_clickhouse_client):
        """Test no alert when budget not exceeded."""
        # Mock ClickHouse result: $50 spent with $100 budget
        mock_clickhouse_client.query.return_value.row_count = 1
        mock_clickhouse_client.query.return_value.first_row = [5000]

        threshold_config = {
            "budget_cents": 10000,
            "period": "monthly",
        }

        result = await alert_engine.evaluate_budget_threshold_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is None


class TestModelBudgetAlert:
    """Tests for model-specific budget alert (Gap #10)."""

    async def test_model_budget_exceeded(self, alert_engine, mock_clickhouse_client):
        """Test model budget alert triggers (Gap #10)."""
        # Mock ClickHouse result: $60 spent on gpt-4 with $50 budget
        mock_clickhouse_client.query.return_value.row_count = 1
        mock_clickhouse_client.query.return_value.first_row = [6000]

        threshold_config = {
            "model": "gpt-4",
            "budget_cents": 5000,
            "period": "monthly",
        }

        result = await alert_engine.evaluate_model_budget_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is not None
        assert result["type"] == AlertType.MODEL_BUDGET_THRESHOLD.value
        assert result["event_data"]["model"] == "gpt-4"
        assert result["event_data"]["budget_cents"] == 5000
        assert result["event_data"]["actual_cost_cents"] == 6000
        assert "gpt-4" in result["title"]


class TestCostSpikeAlert:
    """Tests for cost spike alert evaluation."""

    async def test_cost_spike_detected(self, alert_engine, mock_clickhouse_client):
        """Test alert triggers on cost spike."""
        # Mock average cost: $10/hour, current cost: $20/hour (100% spike)
        avg_result = MagicMock()
        avg_result.row_count = 1
        avg_result.first_row = [1000]
        current_result = MagicMock()
        current_result.row_count = 1
        current_result.first_row = [2000]
        mock_clickhouse_client.query.side_effect = [avg_result, current_result]

        threshold_config = {
            "threshold_percentage": 50,
            "lookback_days": 7,
        }

        result = await alert_engine.evaluate_cost_spike_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is not None
        assert result["type"] == AlertType.COST_SPIKE.value
        assert result["severity"] == AlertSeverity.WARNING.value
        assert result["event_data"]["spike_percentage"] == 100.0

    async def test_no_spike_detected(self, alert_engine, mock_clickhouse_client):
        """Test no alert when no spike."""
        # Mock average cost: $10/hour, current cost: $12/hour (20% spike)
        avg_result = MagicMock()
        avg_result.row_count = 1
        avg_result.first_row = [1000]
        current_result = MagicMock()
        current_result.row_count = 1
        current_result.first_row = [1200]
        mock_clickhouse_client.query.side_effect = [avg_result, current_result]

        threshold_config = {
            "threshold_percentage": 50,
            "lookback_days": 7,
        }

        result = await alert_engine.evaluate_cost_spike_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is None


class TestDailySummaryAlert:
    """Tests for daily summary alert evaluation."""

    async def test_daily_summary_generated(self, alert_engine, mock_clickhouse_client):
        """Test daily summary alert generation."""
        # Mock yesterday's stats: 1000 requests, $50, 3 models, 10 users
        mock_clickhouse_client.query.return_value.row_count = 1
        mock_clickhouse_client.query.return_value.first_row = [1000, 5000, 3, 10]

        threshold_config = {"send_time": "09:00"}

        result = await alert_engine.evaluate_daily_summary_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is not None
        assert result["type"] == AlertType.DAILY_SUMMARY.value
        assert result["severity"] == AlertSeverity.INFO.value
        assert result["event_data"]["total_requests"] == 1000
        assert result["event_data"]["total_cost_cents"] == 5000
        assert result["event_data"]["models_used"] == 3
        assert result["event_data"]["unique_users"] == 10


class TestErrorRateAlert:
    """Tests for error rate alert evaluation."""

    async def test_error_rate_exceeded(self, alert_engine, mock_clickhouse_client):
        """Test alert triggers when error rate high."""
        # Mock: 10 errors out of 100 requests (10% error rate)
        mock_clickhouse_client.query.return_value.row_count = 1
        mock_clickhouse_client.query.return_value.first_row = [100, 10]

        threshold_config = {
            "threshold_percentage": 5.0,
            "lookback_minutes": 60,
        }

        result = await alert_engine.evaluate_error_rate_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is not None
        assert result["type"] == AlertType.ERROR_RATE.value
        assert result["severity"] == AlertSeverity.CRITICAL.value
        assert result["event_data"]["error_rate"] == 10.0
        assert result["event_data"]["error_requests"] == 10
        assert result["event_data"]["total_requests"] == 100

    async def test_error_rate_not_exceeded(self, alert_engine, mock_clickhouse_client):
        """Test no alert when error rate acceptable."""
        # Mock: 2 errors out of 100 requests (2% error rate)
        mock_clickhouse_client.query.return_value.row_count = 1
        mock_clickhouse_client.query.return_value.first_row = [100, 2]

        threshold_config = {
            "threshold_percentage": 5.0,
            "lookback_minutes": 60,
        }

        result = await alert_engine.evaluate_error_rate_alert(
            workspace_id=1,
            threshold_config=threshold_config,
        )

        assert result is None
