"""Unit tests for DevRecommendationEngine helpers and engine core.

Covers:
- app/services/dev_recommendation_engine/_helpers.py
- app/services/dev_recommendation_engine/_engine.py (init, method lists)
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.dev_recommendation_engine._engine import DevRecommendationEngine
from app.services.dev_recommendation_engine._helpers import _HelpersMixin


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_mock_db():
    db = AsyncMock()
    db.execute = AsyncMock(return_value=MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))))
    return db


def make_rule(rule_code: str = "DR-TEST-01", cfg: dict | None = None):
    rule = MagicMock()
    rule.id = 1
    rule.title = f"Test rule {rule_code}"
    rule.rule_code = rule_code
    rule.threshold_config = cfg or {}
    return rule


START = date(2026, 3, 1)
END = date(2026, 3, 31)


# ---------------------------------------------------------------------------
# _HelpersMixin
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_session_id_filter_empty() -> None:
    """Empty session list returns empty string."""
    mixin = _HelpersMixin()
    mixin._active_session_ids = []
    assert mixin._session_id_filter() == ""


@pytest.mark.unit
def test_session_id_filter_single() -> None:
    """Single session ID returns valid AND clause."""
    mixin = _HelpersMixin()
    mixin._active_session_ids = ["sess-abc123"]
    result = mixin._session_id_filter()
    assert "AND session_id IN" in result
    assert "sess-abc123" in result


@pytest.mark.unit
def test_session_id_filter_multiple() -> None:
    """Multiple session IDs are comma-separated."""
    mixin = _HelpersMixin()
    mixin._active_session_ids = ["sess-1", "sess-2", "sess-3"]
    result = mixin._session_id_filter()
    assert "sess-1" in result
    assert "sess-2" in result
    assert "sess-3" in result


@pytest.mark.unit
def test_session_id_filter_escapes_quotes() -> None:
    """Single quotes in session IDs are escaped."""
    mixin = _HelpersMixin()
    mixin._active_session_ids = ["sess-with'quote"]
    result = mixin._session_id_filter()
    assert "\\'" in result


@pytest.mark.unit
def test_make_rec_all_required_keys() -> None:
    """_make_rec returns a dict with all expected keys."""
    mixin = _HelpersMixin()
    rule = make_rule()
    rec = mixin._make_rec(
        rule,
        start_date=START,
        end_date=END,
        description="Test description",
    )
    assert rec["rule_id"] == rule.id
    assert rec["title"] == rule.title
    assert rec["description"] == "Test description"
    assert rec["severity"] == "medium"  # default
    assert rec["estimated_savings_cents_monthly"] == 0  # default
    assert rec["evidence"] == {}  # default
    assert "period_start" in rec
    assert "period_end" in rec


@pytest.mark.unit
def test_make_rec_custom_fields() -> None:
    """_make_rec accepts optional keyword arguments."""
    mixin = _HelpersMixin()
    rule = make_rule()
    rec = mixin._make_rec(
        rule,
        start_date=START,
        end_date=END,
        tool_name="claude_code",
        session_id="sess-xyz",
        description="A custom description",
        severity="high",
        savings_cents=5000,
        savings_label="~$50/month",
        evidence={"key": "value"},
    )
    assert rec["tool_name"] == "claude_code"
    assert rec["session_id"] == "sess-xyz"
    assert rec["severity"] == "high"
    assert rec["estimated_savings_cents_monthly"] == 5000
    assert rec["estimated_savings_label"] == "~$50/month"
    assert rec["evidence"] == {"key": "value"}


# ---------------------------------------------------------------------------
# DevRecommendationEngine.__init__
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_engine_init(db_session) -> None:
    """Engine initialises db and active_session_ids correctly."""
    engine = DevRecommendationEngine(db_session)
    assert engine.db is db_session
    assert engine._active_session_ids == []


# ---------------------------------------------------------------------------
# Method list accessors (just verify they return non-empty lists)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_get_session_end_methods_returns_callables(db_session) -> None:
    engine = DevRecommendationEngine(db_session)
    methods = engine._get_session_end_methods()
    assert len(methods) > 0
    assert all(callable(m) for m in methods)


@pytest.mark.unit
def test_get_nightly_methods_returns_callables(db_session) -> None:
    engine = DevRecommendationEngine(db_session)
    methods = engine._get_nightly_methods()
    assert len(methods) > 0
    assert all(callable(m) for m in methods)


@pytest.mark.unit
def test_get_weekly_methods_returns_callables(db_session) -> None:
    engine = DevRecommendationEngine(db_session)
    methods = engine._get_weekly_methods()
    assert len(methods) > 0
    assert all(callable(m) for m in methods)


@pytest.mark.unit
def test_get_p3_methods_returns_callables(db_session) -> None:
    engine = DevRecommendationEngine(db_session)
    methods = engine._get_p3_methods()
    assert len(methods) > 0
    assert all(callable(m) for m in methods)


@pytest.mark.unit
def test_get_background_methods_includes_p3(db_session) -> None:
    engine = DevRecommendationEngine(db_session)
    with_p3 = engine._get_background_methods(30, include_p3=True)
    without_p3 = engine._get_background_methods(30, include_p3=False)
    assert len(with_p3) >= len(without_p3)


# ---------------------------------------------------------------------------
# generate_for_workspace — session_end_mode path
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_generate_for_workspace_session_end_mode_empty_rules(db_session) -> None:
    """session_end_mode=True with no rules in DB → empty candidates."""
    engine = DevRecommendationEngine(db_session)
    # db_session already returns [] for scalars().all()
    with patch("app.services.dev_recommendation_engine._rules_cm.execute_query") as mock_ch, \
         patch("app.services.dev_recommendation_engine._rules_fa.execute_query") as mock_fa, \
         patch("app.services.dev_recommendation_engine._rules_ba.execute_query") as mock_ba, \
         patch("app.services.dev_recommendation_engine._rules_pt.execute_query") as mock_pt:
        mock_ch.return_value = MagicMock(result_rows=[])
        mock_fa.return_value = MagicMock(result_rows=[])
        mock_ba.return_value = MagicMock(result_rows=[])
        mock_pt.return_value = MagicMock(result_rows=[])

        result = await engine.generate_for_workspace(
            workspace_id=1,
            user_id=1,
            lookback_days=7,
            session_end_mode=True,
            session_ids=["sess-001"],
        )
    assert isinstance(result, list)
    assert result == []
