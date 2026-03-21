"""Tests for WS0.4: savings tracking fix — verify ClickHouse-based actual savings calculation."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest


class _FakeRow:
    """Simulate a ClickHouse query result row."""

    def __init__(self, values):
        self._values = values

    def __getitem__(self, idx):
        return self._values[idx]


class _FakeResult:
    """Simulate clickhouse_connect query result."""

    def __init__(self, rows):
        self._rows = rows

    @property
    def row_count(self):
        return len(self._rows)

    @property
    def first_row(self):
        return self._rows[0] if self._rows else None


def _make_recommendation(
    workspace_id=1,
    implemented_at=None,
    evidence=None,
):
    """Build a lightweight recommendation stub."""
    rec = MagicMock()
    rec.id = 42
    rec.workspace_id = workspace_id
    rec.implemented_at = implemented_at or (datetime.now(UTC) - timedelta(days=14))
    rec.evidence = evidence or {"model": "gpt-4", "feature": "chat"}
    return rec


# ---------------------------------------------------------------------------
# test_actual_savings_calculated_from_clickhouse
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_actual_savings_calculated_from_clickhouse():
    """
    Mock ClickHouse with before cost=7000 cents / after cost=3500 cents over 7 days.
    Verify monthly delta: (7000-3500)/7 * 30 = 15000 cents/month.
    """
    before_result = _FakeResult([[7000, 100]])  # total_cost=7000, count=100
    after_result = _FakeResult([[3500, 90]])     # total_cost=3500, count=90

    mock_ch = MagicMock()
    mock_ch.query = MagicMock(side_effect=[before_result, after_result])

    rec = _make_recommendation()

    with patch(
        "app.workers.tasks.savings_tracking_task.get_clickhouse_client",
        return_value=mock_ch,
    ):
        from app.workers.tasks.savings_tracking_task import _calculate_actual_savings

        savings = await _calculate_actual_savings(rec)

    # (7000 - 3500) / 7 * 30 = 15000
    assert savings == 15000
    assert mock_ch.query.call_count == 2


# ---------------------------------------------------------------------------
# test_no_savings_when_no_before_data
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_no_savings_when_no_before_data():
    """Recommendation with no pre-implementation data should return 0."""
    before_result = _FakeResult([[0, 0]])  # no cost, no requests
    # after_result should not be queried, but provide it to avoid index errors
    after_result = _FakeResult([[500, 10]])

    mock_ch = MagicMock()
    mock_ch.query = MagicMock(side_effect=[before_result, after_result])

    rec = _make_recommendation()

    with patch(
        "app.workers.tasks.savings_tracking_task.get_clickhouse_client",
        return_value=mock_ch,
    ):
        from app.workers.tasks.savings_tracking_task import _calculate_actual_savings

        savings = await _calculate_actual_savings(rec)

    assert savings == 0


# ---------------------------------------------------------------------------
# test_field_reference_correct
# ---------------------------------------------------------------------------
def test_field_reference_correct():
    """
    The task must reference `actual_savings_cents_monthly` on the Recommendation model,
    NOT the non-existent `actual_savings_cents` or `potential_savings_cents`.
    """
    import ast
    import pathlib

    # Use relative path from project root (works on any machine)
    src = pathlib.Path(__file__).resolve().parents[2] / "app" / "workers" / "tasks" / "savings_tracking_task.py"
    src = src.read_text()

    tree = ast.parse(src)

    # Collect all attribute accesses in source
    attrs = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            attrs.add(node.attr)

    # The correct field must be present
    assert "actual_savings_cents_monthly" in attrs, (
        "Task must use actual_savings_cents_monthly"
    )

    # The old incorrect fields must NOT be present
    assert "actual_savings_cents" not in attrs, (
        "Task must NOT reference non-existent actual_savings_cents"
    )
    assert "potential_savings_cents" not in attrs, (
        "Task must NOT reference non-existent potential_savings_cents"
    )


# ---------------------------------------------------------------------------
# test_skip_if_less_than_7_days
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_skip_if_less_than_7_days():
    """If implementation happened less than 7 days ago, return None (skip)."""
    rec = _make_recommendation(implemented_at=datetime.now(UTC) - timedelta(days=3))

    with patch(
        "app.workers.tasks.savings_tracking_task.get_clickhouse_client",
        return_value=MagicMock(),
    ):
        from app.workers.tasks.savings_tracking_task import _calculate_actual_savings

        savings = await _calculate_actual_savings(rec)

    assert savings is None


# ---------------------------------------------------------------------------
# test_negative_savings_clamped_to_zero
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_negative_savings_clamped_to_zero():
    """If costs increased after implementation, savings should be 0 (not negative)."""
    before_result = _FakeResult([[1000, 50]])
    after_result = _FakeResult([[5000, 80]])  # cost went UP

    mock_ch = MagicMock()
    mock_ch.query = MagicMock(side_effect=[before_result, after_result])

    rec = _make_recommendation()

    with patch(
        "app.workers.tasks.savings_tracking_task.get_clickhouse_client",
        return_value=mock_ch,
    ):
        from app.workers.tasks.savings_tracking_task import _calculate_actual_savings

        savings = await _calculate_actual_savings(rec)

    assert savings == 0
