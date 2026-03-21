"""Tests for Slack integration Block Kit formatting."""

from app.services.integrations.slack import format_budget_alert, format_spend_spike


class TestBudgetAlertBlockKit:
    """Test budget alert Block Kit formatting."""

    def test_budget_alert_block_kit_format(self):
        """Verify budget alert produces correct Block Kit structure."""
        alert_event = {
            "title": "Budget threshold exceeded",
            "severity": "warning",
            "message": "Workspace spending has reached 80% of the monthly budget.",
        }

        result = format_budget_alert(alert_event)

        assert "blocks" in result
        blocks = result["blocks"]
        assert len(blocks) == 3

        # Header block
        assert blocks[0]["type"] == "header"
        assert ":warning:" in blocks[0]["text"]["text"]
        assert "Budget threshold exceeded" in blocks[0]["text"]["text"]

        # Section block with message
        assert blocks[1]["type"] == "section"
        assert "80%" in blocks[1]["text"]["text"]

        # Context block with severity
        assert blocks[2]["type"] == "context"
        assert "WARNING" in blocks[2]["elements"][0]["text"]

    def test_budget_alert_critical_severity(self):
        """Critical severity uses rotating_light emoji."""
        alert_event = {"title": "Budget exceeded", "severity": "critical", "message": "Over budget"}

        result = format_budget_alert(alert_event)
        assert ":rotating_light:" in result["blocks"][0]["text"]["text"]

    def test_budget_alert_info_severity(self):
        """Info severity uses information_source emoji."""
        alert_event = {"title": "Budget update", "severity": "info", "message": "Normal spend"}

        result = format_budget_alert(alert_event)
        assert ":information_source:" in result["blocks"][0]["text"]["text"]


class TestSpendSpikeBlockKit:
    """Test spend spike Block Kit formatting."""

    def test_spend_spike_block_kit_format(self):
        """Verify spend spike alert produces correct Block Kit structure."""
        alert_event = {
            "message": "Cost spike detected for workspace prod-main.",
            "event_data": {
                "spike_percentage": 250,
                "current_cost_cents": 5000,
                "average_cost_cents": 2000,
            },
        }

        result = format_spend_spike(alert_event)

        assert "blocks" in result
        blocks = result["blocks"]
        assert len(blocks) == 3

        # Header with percentage
        assert blocks[0]["type"] == "header"
        assert "250%" in blocks[0]["text"]["text"]

        # Message section
        assert blocks[1]["type"] == "section"
        assert "Cost spike" in blocks[1]["text"]["text"]

        # Fields section with costs
        assert blocks[2]["type"] == "section"
        fields = blocks[2]["fields"]
        assert len(fields) == 2
        assert "$50.00" in fields[0]["text"]  # current_cost_cents / 100
        assert "$20.00" in fields[1]["text"]  # average_cost_cents / 100
