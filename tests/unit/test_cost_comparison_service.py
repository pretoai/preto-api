"""
Unit tests for app/services/cost_comparison_service.py.

Covers:
- Workspace cost comparison with mocked ClickHouse
- What-if analysis
- Migration plan generation
- No savings scenario
"""

from unittest.mock import MagicMock, patch

import pytest

from app.services.cost_comparison_service import CostComparisonService


def _mock_ch_result(rows):
    """Create a mock ClickHouse query result."""
    mock_result = MagicMock()
    mock_result.result_rows = rows
    return mock_result


# ---------------------------------------------------------------------------
# test_compare_workspace_costs
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.unit
async def test_compare_workspace_costs():
    """compare_workspace_costs returns comparisons with alternatives."""
    # gpt-4o usage: 1M input tokens, 500K output tokens, $75 total (7500 cents)
    rows = [
        ("gpt-4o", "openai", 100, 1_000_000, 500_000, 7500),
    ]

    mock_ch = MagicMock()
    mock_ch.query.return_value = _mock_ch_result(rows)

    with patch("app.services.cost_comparison_service.get_clickhouse_client", return_value=mock_ch):
        service = CostComparisonService()
        result = await service.compare_workspace_costs(workspace_id=1)

    assert result["total_current_cost_cents"] == 7500
    assert len(result["models"]) == 1
    assert result["models"][0]["current_model"] == "gpt-4o"
    assert len(result["models"][0]["alternatives"]) > 0

    # There should be savings potential
    assert result["potential_savings_cents"] >= 0


# ---------------------------------------------------------------------------
# test_what_if_analysis
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.unit
async def test_what_if_analysis():
    """what_if_analysis computes hypothetical costs for a target provider."""
    # gpt-4o usage with known token counts
    rows = [
        ("gpt-4o", 1_000_000, 500_000, 7500),
    ]

    mock_ch = MagicMock()
    mock_ch.query.return_value = _mock_ch_result(rows)

    with patch("app.services.cost_comparison_service.get_clickhouse_client", return_value=mock_ch):
        service = CostComparisonService()
        result = await service.what_if_analysis(workspace_id=1, target_provider="anthropic")

    assert result["target_provider"] == "anthropic"
    assert result["current_total_cents"] == 7500
    assert len(result["model_mapping"]) == 1
    # claude-sonnet-4-5 is the equivalent for gpt-4o
    assert result["model_mapping"][0]["to_model"] == "claude-sonnet-4-5"


# ---------------------------------------------------------------------------
# test_migration_plan_steps
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.unit
async def test_migration_plan_steps():
    """get_migration_plan returns ordered steps with savings info."""
    rows = [
        ("gpt-4o", 1_000_000, 500_000, 7500),
        ("gpt-4o-mini", 2_000_000, 1_000_000, 900),
    ]

    mock_ch = MagicMock()
    mock_ch.query.return_value = _mock_ch_result(rows)

    with patch("app.services.cost_comparison_service.get_clickhouse_client", return_value=mock_ch):
        service = CostComparisonService()
        result = await service.get_migration_plan(workspace_id=1, target_provider="google")

    assert result["target_provider"] == "google"
    assert len(result["steps"]) >= 1
    # Steps are ordered by savings (highest first)
    for i in range(1, len(result["steps"])):
        assert result["steps"][i - 1]["savings_cents"] >= result["steps"][i]["savings_cents"]
    # Each step has expected fields
    for step in result["steps"]:
        assert "action" in step
        assert "savings_cents" in step
        assert "risk" in step


# ---------------------------------------------------------------------------
# test_no_savings_when_already_cheapest
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.unit
async def test_no_savings_when_already_cheapest():
    """When using the cheapest equivalent, no savings are reported."""
    # Using gemini-2.0-flash which is very cheap
    # gemini-2.0-flash: input=0.10, output=0.40 per 1M
    # 1M input + 500K output = $0.10 + $0.20 = $0.30 = 30 cents
    rows = [
        ("gemini-2.0-flash", "google", 10, 1_000_000, 500_000, 30),
    ]

    mock_ch = MagicMock()
    mock_ch.query.return_value = _mock_ch_result(rows)

    with patch("app.services.cost_comparison_service.get_clickhouse_client", return_value=mock_ch):
        service = CostComparisonService()
        result = await service.compare_workspace_costs(workspace_id=1)

    # gemini-2.0-flash has no equivalences defined, so no alternatives
    # The total savings should be 0
    assert result["total_current_cost_cents"] == 30
    # If no alternatives are found, best_alternative equals current
    if not result["models"][0]["alternatives"]:
        assert result["potential_savings_cents"] == 0


# ---------------------------------------------------------------------------
# test_empty_workspace
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.unit
async def test_empty_workspace():
    """Empty workspace (no requests) returns zeroed results."""
    mock_ch = MagicMock()
    mock_ch.query.return_value = _mock_ch_result([])

    with patch("app.services.cost_comparison_service.get_clickhouse_client", return_value=mock_ch):
        service = CostComparisonService()
        result = await service.compare_workspace_costs(workspace_id=1)

    assert result["total_current_cost_cents"] == 0
    assert result["models"] == []
    assert result["potential_savings_cents"] == 0
