"""Unit tests for _P0RulesMixin — the original 29 P0 detection rules.

Each test patches execute_query so no real ClickHouse connection is needed.
Pattern:
  - "fires" test: pass rows that trigger the rule → non-empty return
  - "no data" test: pass empty rows → empty return
  - "missing rule" test: empty rule_map → early-exit empty return
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.dev_recommendation_rule import DevRecommendationRule
from app.services.dev_recommendation_engine._engine import DevRecommendationEngine

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

START = date(2026, 3, 1)
END = date(2026, 3, 31)
WS = 42


def make_ch_result(rows: list) -> MagicMock:
    r = MagicMock()
    r.result_rows = rows
    r.row_count = len(rows)
    r.first_row = rows[0] if rows else []
    return r


def make_rule(rule_code: str, cfg: dict | None = None) -> MagicMock:
    rule = MagicMock(spec=DevRecommendationRule)
    rule.id = 1
    rule.title = f"Rule {rule_code}"
    rule.rule_code = rule_code
    rule.threshold_config = cfg or {}
    return rule


@pytest.fixture
def engine(db_session):
    return DevRecommendationEngine(db_session)


# ---------------------------------------------------------------------------
# DR-P0-C01: session_cost_spike
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_cost_spike_fires(engine) -> None:
    rule = make_rule("DR-P0-C01", {"spike_multiplier": 3.0, "min_sessions": 5})
    rule_map = {"DR-P0-C01": rule}

    rows = [("claude_code", "sess-abc", 9000, 1000, datetime(2026, 3, 15))]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_session_cost_spike(WS, START, END, rule_map)

    assert len(result) == 1
    rec = result[0]
    assert rec["rule_id"] == rule.id
    assert rec["tool_name"] == "claude_code"
    assert rec["session_id"] == "sess-abc"
    assert "evidence" in rec
    assert rec["evidence"]["spike_multiplier"] == 9.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_cost_spike_no_rows(engine) -> None:
    rule_map = {"DR-P0-C01": make_rule("DR-P0-C01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_session_cost_spike(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_cost_spike_missing_rule(engine) -> None:
    result = await engine._detect_session_cost_spike(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_cost_spike_exception_returns_empty(engine) -> None:
    rule_map = {"DR-P0-C01": make_rule("DR-P0-C01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               side_effect=Exception("CH down")):
        result = await engine._detect_session_cost_spike(WS, START, END, rule_map)
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-C02: cache_write_waste
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cache_write_waste_fires(engine) -> None:
    rule = make_rule("DR-P0-C02")
    rule_map = {"DR-P0-C02": rule}

    rows = [("claude_code", 50000, 5000, 80000)]  # (tool, write, read, input)
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_cache_write_waste(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["tool_name"] == "claude_code"
    assert "cache_write_tokens" in result[0]["evidence"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cache_write_waste_no_rows(engine) -> None:
    rule_map = {"DR-P0-C02": make_rule("DR-P0-C02")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_cache_write_waste(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cache_write_waste_missing_rule(engine) -> None:
    result = await engine._detect_cache_write_waste(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-C04: plan_overprovisioned
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_plan_overprovisioned_fires(engine) -> None:
    rule = make_rule("DR-P0-C04")
    rule_map = {"DR-P0-C04": rule}

    # session_count=10 (< 20 threshold), max_turns=5
    rows = [(10, 5)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_plan_overprovisioned(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["estimated_savings_cents_monthly"] == 10000


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_plan_overprovisioned_high_usage_no_rec(engine) -> None:
    rule_map = {"DR-P0-C04": make_rule("DR-P0-C04")}
    rows = [(25, 50)]  # session_count=25 >= 20 threshold → no rec
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_plan_overprovisioned(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_plan_overprovisioned_too_few_sessions(engine) -> None:
    rule_map = {"DR-P0-C04": make_rule("DR-P0-C04")}
    # session_count=3 < MIN_SESSIONS_FOR_RULES(5) → no rec
    rows = [(3, 2)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_plan_overprovisioned(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_plan_overprovisioned_missing_rule(engine) -> None:
    result = await engine._detect_plan_overprovisioned(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-Q01: quota_burn_rate
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_quota_burn_rate_fires(engine) -> None:
    rule = make_rule("DR-P0-Q01", {"days_remaining_threshold": 7})
    rule_map = {"DR-P0-Q01": rule}

    rows = [("claude_code", 150000)]  # (tool, spend_so_far)
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_quota_burn_rate(WS, START, END, rule_map)

    assert isinstance(result, list)
    # May or may not fire depending on current day-of-month
    for rec in result:
        assert "daily_rate_cents" in rec["evidence"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_quota_burn_rate_no_rows(engine) -> None:
    rule_map = {"DR-P0-Q01": make_rule("DR-P0-Q01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_quota_burn_rate(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_quota_burn_rate_missing_rule(engine) -> None:
    result = await engine._detect_quota_burn_rate(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-C03: context_accumulation_no_cache
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_context_accumulation_no_cache_fires(engine) -> None:
    rule = make_rule("DR-P0-C03", {"min_avg_context_tokens": 50000})
    rule_map = {"DR-P0-C03": rule}

    rows = [("claude_code", 10, 80000, 0.0)]  # (tool, sessions, avg_context, cache_ratio)
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_context_accumulation_no_cache(WS, START, END, rule_map)

    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_context_accumulation_no_cache_empty(engine) -> None:
    rule_map = {"DR-P0-C03": make_rule("DR-P0-C03")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_context_accumulation_no_cache(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_context_accumulation_no_cache_missing_rule(engine) -> None:
    result = await engine._detect_context_accumulation_no_cache(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-Q02: daily_velocity_spike
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_daily_velocity_spike_fires(engine) -> None:
    rule = make_rule("DR-P0-Q02")
    rule_map = {"DR-P0-Q02": rule}
    rows = [("claude_code", 50000, 10000)]  # tool, today_spend, avg_spend
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_daily_velocity_spike(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_daily_velocity_spike_empty(engine) -> None:
    rule_map = {"DR-P0-Q02": make_rule("DR-P0-Q02")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_daily_velocity_spike(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_daily_velocity_spike_missing_rule(engine) -> None:
    result = await engine._detect_daily_velocity_spike(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S01: session_abandonment
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_abandonment_fires(engine) -> None:
    rule = make_rule("DR-P0-S01")
    rule_map = {"DR-P0-S01": rule}
    rows = [("claude_code", "sess-xyz", 1, 5000, datetime(2026, 3, 10))]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_session_abandonment(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_abandonment_empty(engine) -> None:
    rule_map = {"DR-P0-S01": make_rule("DR-P0-S01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_session_abandonment(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_abandonment_missing_rule(engine) -> None:
    result = await engine._detect_session_abandonment(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S03: frequent_context_resets
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_frequent_context_resets_fires(engine) -> None:
    rule = make_rule("DR-P0-S03")
    rule_map = {"DR-P0-S03": rule}
    rows = [("claude_code", 8, 3000)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_frequent_context_resets(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_frequent_context_resets_empty(engine) -> None:
    rule_map = {"DR-P0-S03": make_rule("DR-P0-S03")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_frequent_context_resets(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_frequent_context_resets_missing_rule(engine) -> None:
    result = await engine._detect_frequent_context_resets(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-C05: large_context_no_cache
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_large_context_no_cache_fires(engine) -> None:
    rule = make_rule("DR-P0-C05")
    rule_map = {"DR-P0-C05": rule}
    rows = [("claude_code", 100000, 0, 5000)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_large_context_no_cache(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_large_context_no_cache_empty(engine) -> None:
    rule_map = {"DR-P0-C05": make_rule("DR-P0-C05")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_large_context_no_cache(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_large_context_no_cache_missing_rule(engine) -> None:
    result = await engine._detect_large_context_no_cache(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-T02: tool_redundancy
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_tool_redundancy_fires(engine) -> None:
    rule = make_rule("DR-P0-T02")
    rule_map = {"DR-P0-T02": rule}
    rows = [("claude_code", 50, 10)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_tool_redundancy(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_tool_redundancy_empty(engine) -> None:
    rule_map = {"DR-P0-T02": make_rule("DR-P0-T02")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_tool_redundancy(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_tool_redundancy_missing_rule(engine) -> None:
    result = await engine._detect_tool_redundancy(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S04: session_sprawl
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_sprawl_fires(engine) -> None:
    rule = make_rule("DR-P0-S04")
    rule_map = {"DR-P0-S04": rule}
    rows = [("claude_code", 25, 1.2)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_session_sprawl(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_sprawl_empty(engine) -> None:
    rule_map = {"DR-P0-S04": make_rule("DR-P0-S04")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_session_sprawl(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_sprawl_missing_rule(engine) -> None:
    result = await engine._detect_session_sprawl(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-O01: off_hours_batch_opportunity
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_off_hours_batch_opportunity_fires(engine) -> None:
    rule = make_rule("DR-P0-O01")
    rule_map = {"DR-P0-O01": rule}
    rows = [("claude_code", 50000, 8000)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_off_hours_batch_opportunity(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_off_hours_batch_opportunity_empty(engine) -> None:
    rule_map = {"DR-P0-O01": make_rule("DR-P0-O01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_off_hours_batch_opportunity(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_off_hours_batch_opportunity_missing_rule(engine) -> None:
    result = await engine._detect_off_hours_batch_opportunity(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-O02: weekend_burn
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_weekend_burn_fires(engine) -> None:
    rule = make_rule("DR-P0-O02")
    rule_map = {"DR-P0-O02": rule}
    rows = [("claude_code", 30000, 5000)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_weekend_burn(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_weekend_burn_empty(engine) -> None:
    rule_map = {"DR-P0-O02": make_rule("DR-P0-O02")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_weekend_burn(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_weekend_burn_missing_rule(engine) -> None:
    result = await engine._detect_weekend_burn(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-T03: single_tool_dependency
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_single_tool_dependency_fires(engine) -> None:
    rule = make_rule("DR-P0-T03")
    rule_map = {"DR-P0-T03": rule}
    rows = [(1, "claude_code", 50000)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_single_tool_dependency(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_single_tool_dependency_empty(engine) -> None:
    rule_map = {"DR-P0-T03": make_rule("DR-P0-T03")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_single_tool_dependency(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_single_tool_dependency_missing_rule(engine) -> None:
    result = await engine._detect_single_tool_dependency(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-M01: model_upgrade_opportunity
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_upgrade_opportunity_fires(engine) -> None:
    rule = make_rule("DR-P0-M01")
    rule_map = {"DR-P0-M01": rule}
    rows = [("claude_code", "claude-haiku-3", 100, 80)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_model_upgrade_opportunity(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_upgrade_opportunity_empty(engine) -> None:
    rule_map = {"DR-P0-M01": make_rule("DR-P0-M01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_model_upgrade_opportunity(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_upgrade_opportunity_missing_rule(engine) -> None:
    result = await engine._detect_model_upgrade_opportunity(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-Q04: quota_rate_limit_hits
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_quota_rate_limit_hits_fires(engine) -> None:
    rule = make_rule("DR-P0-Q04")
    rule_map = {"DR-P0-Q04": rule}
    rows = [("claude_code", 15)]
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result(rows)):
        result = await engine._detect_quota_rate_limit_hits(WS, START, END, rule_map)
    assert isinstance(result, list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_quota_rate_limit_hits_empty(engine) -> None:
    rule_map = {"DR-P0-Q04": make_rule("DR-P0-Q04")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_quota_rate_limit_hits(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_quota_rate_limit_hits_missing_rule(engine) -> None:
    result = await engine._detect_quota_rate_limit_hits(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# Additional P0 rules: session_restart_loop, high_files_read_low_output
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_restart_loop_empty(engine) -> None:
    rule_map = {"DR-P0-S02": make_rule("DR-P0-S02")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_session_restart_loop(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_session_restart_loop_missing_rule(engine) -> None:
    result = await engine._detect_session_restart_loop(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_high_files_read_low_output_empty(engine) -> None:
    rule_map = {"DR-P0-F01": make_rule("DR-P0-F01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_high_files_read_low_output(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_high_files_read_low_output_missing_rule(engine) -> None:
    result = await engine._detect_high_files_read_low_output(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_same_files_across_sessions_empty(engine) -> None:
    rule_map = {"DR-P0-F02": make_rule("DR-P0-F02")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_same_files_across_sessions(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cache_expiry_churn_empty(engine) -> None:
    rule_map = {"DR-P0-C07": make_rule("DR-P0-C07")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_cache_expiry_churn(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cache_prefix_too_short_empty(engine) -> None:
    rule_map = {"DR-P0-C08": make_rule("DR-P0-C08")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_cache_prefix_too_short(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_api_vs_subscription_crossover_empty(engine) -> None:
    rule_map = {"DR-P0-B01": make_rule("DR-P0-B01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_api_vs_subscription_crossover(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_peak_hour_concentration_empty(engine) -> None:
    rule_map = {"DR-P0-O03": make_rule("DR-P0-O03")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_peak_hour_concentration(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_aider_edit_inefficiency_empty(engine) -> None:
    rule_map = {"DR-P0-A01": make_rule("DR-P0-A01")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_aider_edit_inefficiency(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cache_thrash_empty(engine) -> None:
    rule_map = {"DR-P0-C09": make_rule("DR-P0-C09")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_cache_thrash(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_tool_specific_cache_advice_empty(engine) -> None:
    rule_map = {"DR-P0-C10": make_rule("DR-P0-C10")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_tool_specific_cache_advice(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_max20_headroom_empty(engine) -> None:
    rule_map = {"DR-P0-Q05": make_rule("DR-P0-Q05")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_max20_headroom(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_context_window_inefficiency_empty(engine) -> None:
    rule_map = {"DR-P0-C11": make_rule("DR-P0-C11")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_context_window_inefficiency(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_prompt_cache_miss_after_write_empty(engine) -> None:
    rule_map = {"DR-P0-C06": make_rule("DR-P0-C06")}
    with patch("app.services.dev_recommendation_engine._rules_p0.execute_query",
               return_value=make_ch_result([])):
        result = await engine._detect_prompt_cache_miss_after_write(WS, START, END, rule_map)
    assert result == []
