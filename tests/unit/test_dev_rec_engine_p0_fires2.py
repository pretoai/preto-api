"""Fires-path tests for uncovered _rules_p0.py branches.

Many existing p0 tests used incorrect rule codes (e.g. "DR-P0-S01" instead of
"DR-P0-Q08"), causing the method to return [] immediately and leaving the fires
branches uncovered. This file corrects those and adds tests for the newly-added
methods (_detect_api_vs_subscription_crossover through _detect_tool_specific_cache_advice).
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pytest

from app.models.dev_recommendation_rule import DevRecommendationRule
from app.services.dev_recommendation_engine._engine import DevRecommendationEngine

P0 = "app.services.dev_recommendation_engine._rules_p0.execute_query"

START = date(2026, 3, 1)
END = date(2026, 3, 31)
WS = 42
TODAY = date.today()


def make_ch_result(rows: list) -> MagicMock:
    r = MagicMock()
    r.result_rows = rows
    r.row_count = len(rows)
    r.first_row = rows[0] if rows else []
    return r


def make_rule(code: str, cfg: dict | None = None) -> MagicMock:
    r = MagicMock(spec=DevRecommendationRule)
    r.id = 1
    r.title = f"Rule {code}"
    r.rule_code = code
    r.threshold_config = cfg or {}
    return r


@pytest.fixture
def engine(db_session):
    return DevRecommendationEngine(db_session)


# ---------------------------------------------------------------------------
# DR-P0-Q02: daily_velocity_spike — fires needs 7+ rows with today spiking
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_daily_velocity_spike_fires_with_today(engine) -> None:
    """7+ rows; today's cost is 10× daily avg → fires."""
    rule = make_rule("DR-P0-Q02", {"spike_multiplier": 2.0})
    rule_map = {"DR-P0-Q02": rule}

    base = 1000
    rows = [(TODAY - timedelta(days=i), base) for i in range(6, 0, -1)]
    rows.append((TODAY, base * 10))  # spike today

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_daily_velocity_spike(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["today_cost_cents"] == base * 10
    assert result[0]["evidence"]["spike_multiplier"] >= 2.0


# ---------------------------------------------------------------------------
# DR-P0-Q05: quota_rate_limit_hits
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_quota_rate_limit_hits_fires(engine) -> None:
    rule = make_rule("DR-P0-Q05")
    rule_map = {"DR-P0-Q05": rule}
    rows = [("claude_code", 7)]  # (tool_name, error_count)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_quota_rate_limit_hits(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["error_count_429"] == 7


@pytest.mark.unit
@pytest.mark.asyncio
async def test_quota_rate_limit_hits_missing_rule(engine) -> None:
    result = await engine._detect_quota_rate_limit_hits(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-Q08: session_abandonment  (existing test used wrong key DR-P0-S01)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_session_abandonment_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-Q08")
    rule_map = {"DR-P0-Q08": rule}
    rows = [("claude_code", 20, 8)]  # (tool, total, abandoned)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_session_abandonment(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["abandoned_sessions"] == 8
    assert result[0]["evidence"]["total_sessions"] == 20


# ---------------------------------------------------------------------------
# DR-P0-S01: session_restart_loop
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_session_restart_loop_fires(engine) -> None:
    rule = make_rule("DR-P0-S01")
    rule_map = {"DR-P0-S01": rule}
    rows = [("claude_code", 5)]  # (tool_name, rapid_restarts)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_session_restart_loop(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["rapid_restart_count"] == 5


@pytest.mark.unit
@pytest.mark.asyncio
async def test_session_restart_loop_missing_rule(engine) -> None:
    result = await engine._detect_session_restart_loop(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S02: frequent_context_resets  (existing test used wrong key DR-P0-S03)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_frequent_context_resets_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-S02")
    rule_map = {"DR-P0-S02": rule}
    rows = [("claude_code", 4)]  # (tool_name, sessions_with_resets)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_frequent_context_resets(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["sessions_with_resets"] == 4


# ---------------------------------------------------------------------------
# DR-P0-Q07: high_files_read_low_output
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_high_files_read_low_output_fires(engine) -> None:
    rule = make_rule("DR-P0-Q07")
    rule_map = {"DR-P0-Q07": rule}
    rows = [("claude_code", 8.5, 150.0, 10)]  # (tool, avg_files, avg_completion, sessions)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_high_files_read_low_output(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["avg_files_per_turn"] == 8.5
    assert ev["sessions_analysed"] == 10


@pytest.mark.unit
@pytest.mark.asyncio
async def test_high_files_read_low_output_missing_rule(engine) -> None:
    result = await engine._detect_high_files_read_low_output(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S07: same_files_across_sessions
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_same_files_across_sessions_fires(engine) -> None:
    rule = make_rule("DR-P0-S07")
    rule_map = {"DR-P0-S07": rule}
    rows = [
        ("claude_code", "app/main.py", 7),
        ("claude_code", "app/config.py", 5),
    ]  # (tool, file, session_count)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_same_files_across_sessions(WS, START, END, rule_map)

    assert len(result) == 1
    assert "top_repeated_files" in result[0]["evidence"]
    assert result[0]["evidence"]["top_repeated_files"][0]["session_count"] == 7


@pytest.mark.unit
@pytest.mark.asyncio
async def test_same_files_across_sessions_missing_rule(engine) -> None:
    result = await engine._detect_same_files_across_sessions(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-CA01: prompt_cache_miss_after_write
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_prompt_cache_miss_after_write_fires(engine) -> None:
    rule = make_rule("DR-P0-CA01")
    rule_map = {"DR-P0-CA01": rule}
    rows = [("claude_code", 10, 5000.0, 200.0)]  # (tool, sessions, avg_write, avg_read)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_prompt_cache_miss_after_write(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["avg_cache_write_tokens"] == 5000
    assert ev["avg_cache_read_tokens"] == 200


@pytest.mark.unit
@pytest.mark.asyncio
async def test_prompt_cache_miss_after_write_missing_rule(engine) -> None:
    result = await engine._detect_prompt_cache_miss_after_write(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-CA02: cache_expiry_churn
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cache_expiry_churn_fires(engine) -> None:
    rule = make_rule("DR-P0-CA02")
    rule_map = {"DR-P0-CA02": rule}
    rows = [("claude_code", 4)]  # (tool_name, expiry_events)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_cache_expiry_churn(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["cache_expiry_events"] == 4


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cache_expiry_churn_missing_rule(engine) -> None:
    result = await engine._detect_cache_expiry_churn(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-CA03: large_context_no_cache  (existing test used wrong key DR-P0-C05)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_large_context_no_cache_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-CA03")
    rule_map = {"DR-P0-CA03": rule}
    rows = [("claude_code", 50, 75000.0)]  # (tool, turns, avg_ctx)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_large_context_no_cache(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["avg_context_tokens"] == 75000
    assert result[0]["evidence"]["turns_with_large_context"] == 50


# ---------------------------------------------------------------------------
# DR-P0-CA05: cache_prefix_too_short
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cache_prefix_too_short_fires(engine) -> None:
    rule = make_rule("DR-P0-CA05")
    rule_map = {"DR-P0-CA05": rule}
    rows = [("claude_code", 0.15, 25)]  # (tool, avg_ratio, turns)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_cache_prefix_too_short(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["evidence"]["avg_cache_prefix_pct"] == 15.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cache_prefix_too_short_missing_rule(engine) -> None:
    result = await engine._detect_cache_prefix_too_short(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-C05: api_vs_subscription_crossover
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_api_vs_subscription_crossover_fires(engine) -> None:
    rule = make_rule("DR-P0-C05")
    rule_map = {"DR-P0-C05": rule}
    # total_cost_usd=25.0; with 30-day window, monthly_proj = 25.0 > 20 → fires
    rows = [("claude_code", 25.0, 50)]  # (tool, total_cost_usd, sessions)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_api_vs_subscription_crossover(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["estimated_savings_cents_monthly"] > 0
    assert result[0]["evidence"]["period_cost_usd"] == 25.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_api_vs_subscription_crossover_below_threshold_skipped(engine) -> None:
    """Monthly projection < $20 → filtered out by Python-side check."""
    rule = make_rule("DR-P0-C05")
    rule_map = {"DR-P0-C05": rule}
    rows = [("claude_code", 5.0, 10)]  # too low to fire

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_api_vs_subscription_crossover(WS, START, END, rule_map)

    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-C06: tool_redundancy  (existing test used wrong key DR-P0-T02)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_tool_redundancy_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-C06")
    rule_map = {"DR-P0-C06": rule}
    rows = [(["claude_code", "aider"], 15.0)]  # (tools_list, total_cost)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_tool_redundancy(WS, START, END, rule_map)

    assert len(result) == 1
    assert "tools_used" in result[0]["evidence"]
    assert len(result[0]["evidence"]["tools_used"]) == 2


# ---------------------------------------------------------------------------
# DR-P0-C07: session_sprawl  (existing test used wrong key DR-P0-S04)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_session_sprawl_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-C07")
    rule_map = {"DR-P0-C07": rule}
    rows = [("claude_code", 15, 2.1)]  # (tool, total_sessions, avg_turns)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_session_sprawl(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["tool_name"] == "claude_code"


# ---------------------------------------------------------------------------
# DR-P0-C08: off_hours_batch_opportunity  (existing test used wrong key DR-P0-O01)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_off_hours_batch_opportunity_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-C08")
    rule_map = {"DR-P0-C08": rule}
    rows = [("claude_code", 60, 10, 75000)]  # (tool, peak_turns, offpeak_turns, avg_peak_ctx)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_off_hours_batch_opportunity(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["peak_turns"] == 60
    assert ev["avg_peak_context_tokens"] == 75000


# ---------------------------------------------------------------------------
# DR-P0-Q03: weekend_burn  (existing test used wrong key DR-P0-O02)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_weekend_burn_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-Q03")
    rule_map = {"DR-P0-Q03": rule}
    rows = [("claude_code", 15.0, 30.0)]  # (tool, weekend_cost, total_cost)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_weekend_burn(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["weekend_pct"] == 50.0
    assert ev["weekend_cost_usd"] == 15.0


# ---------------------------------------------------------------------------
# DR-P0-Q04: max20_headroom
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_max20_headroom_fires(engine) -> None:
    rule = make_rule("DR-P0-Q04")
    rule_map = {"DR-P0-Q04": rule}
    rows = [("claude_code", 500, 90.0)]  # (tool, total_turns, total_cost)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_max20_headroom(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["plan_type"] == "max_20"
    assert ev["total_turns"] == 500


@pytest.mark.unit
@pytest.mark.asyncio
async def test_max20_headroom_missing_rule(engine) -> None:
    result = await engine._detect_max20_headroom(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-Q06: context_window_inefficiency
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_context_window_inefficiency_fires(engine) -> None:
    rule = make_rule("DR-P0-Q06")
    rule_map = {"DR-P0-Q06": rule}
    rows = [("claude_code", 120000, 180000, 10, 50)]  # (tool, avg_input, max_input, near_limit, total)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_context_window_inefficiency(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["near_limit_turns"] == 10
    assert ev["near_limit_pct"] == 20.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_context_window_inefficiency_missing_rule(engine) -> None:
    result = await engine._detect_context_window_inefficiency(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S03: peak_hour_concentration
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_peak_hour_concentration_fires(engine) -> None:
    rule = make_rule("DR-P0-S03")
    rule_map = {"DR-P0-S03": rule}
    # 25 turns in hour 14, 5 in hour 15 → total=30, top_pct=83% > 40%
    rows = [("claude_code", 14, 25), ("claude_code", 15, 5)]

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_peak_hour_concentration(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["peak_hour_utc"] == 14
    assert ev["peak_hour_pct"] > 40


@pytest.mark.unit
@pytest.mark.asyncio
async def test_peak_hour_concentration_below_threshold(engine) -> None:
    """If top hour < 40% of total, no rec."""
    rule = make_rule("DR-P0-S03")
    rule_map = {"DR-P0-S03": rule}
    # Evenly spread: 10 turns each in 4 hours → top_pct=25% < 40%
    rows = [("claude_code", h, 10) for h in range(4)]

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_peak_hour_concentration(WS, START, END, rule_map)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_peak_hour_concentration_missing_rule(engine) -> None:
    result = await engine._detect_peak_hour_concentration(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S04: single_tool_dependency  (existing test used wrong key DR-P0-T03)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_single_tool_dependency_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-S04")
    rule_map = {"DR-P0-S04": rule}
    rows = [(["claude_code"], 75)]  # (tools_list length=1, total_turns)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_single_tool_dependency(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["tool_name"] == "claude_code"
    assert ev["total_turns"] == 75


# ---------------------------------------------------------------------------
# DR-P0-S05: model_upgrade_opportunity  (existing test used wrong key DR-P0-M01)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_model_upgrade_opportunity_fires_correct_key(engine) -> None:
    rule = make_rule("DR-P0-S05")
    rule_map = {"DR-P0-S05": rule}
    rows = [("claude_code", "claude-opus-4-6", 150.0, 5000.0, 30, 10.0)]

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_model_upgrade_opportunity(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["model"] == "claude-opus-4-6"
    assert ev["turns"] == 30


@pytest.mark.unit
@pytest.mark.asyncio
async def test_model_upgrade_opportunity_missing_rule(engine) -> None:
    result = await engine._detect_model_upgrade_opportunity(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-S06: aider_edit_inefficiency
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_aider_edit_inefficiency_fires(engine) -> None:
    rule = make_rule("DR-P0-S06")
    rule_map = {"DR-P0-S06": rule}
    ch_rows = [
        ("sess-1", 15, 0, 5, 0.10),  # (session_id, files_read, files_written, turns, cost)
        ("sess-2", 12, 1, 8, 0.15),
    ]
    # The method iterates over the result object directly (not .result_rows)
    mock_result = MagicMock()
    mock_result.__iter__ = MagicMock(return_value=iter(ch_rows))
    mock_result.__len__ = MagicMock(return_value=len(ch_rows))
    mock_result.__bool__ = MagicMock(return_value=True)

    with patch(P0, return_value=mock_result):
        result = await engine._detect_aider_edit_inefficiency(WS, START, END, rule_map)

    assert len(result) == 1
    assert result[0]["tool_name"] == "aider"
    ev = result[0]["evidence"]
    assert ev["wasteful_sessions"] == 2


@pytest.mark.unit
@pytest.mark.asyncio
async def test_aider_edit_inefficiency_missing_rule(engine) -> None:
    result = await engine._detect_aider_edit_inefficiency(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-CA04: cache_thrash
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cache_thrash_fires(engine) -> None:
    rule = make_rule("DR-P0-CA04")
    rule_map = {"DR-P0-CA04": rule}
    rows = [("claude_code", 200000, 50000, 5.0)]  # (tool, total_writes, total_reads, total_cost)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_cache_thrash(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["cache_write_tokens"] == 200000
    assert ev["cache_read_tokens"] == 50000
    assert ev["cache_read_back_pct"] == 25.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cache_thrash_missing_rule(engine) -> None:
    result = await engine._detect_cache_thrash(WS, START, END, {})
    assert result == []


# ---------------------------------------------------------------------------
# DR-P0-CA06: tool_specific_cache_advice
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_tool_specific_cache_advice_fires_claude_code(engine) -> None:
    rule = make_rule("DR-P0-CA06")
    rule_map = {"DR-P0-CA06": rule}
    rows = [("claude_code", 10, 500.0, 25000.0, 2.5)]  # (tool, sessions, avg_write, avg_input, total_cost)

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_tool_specific_cache_advice(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["avg_cache_write_tokens"] == 500
    assert ev["avg_input_tokens"] == 25000
    assert "Enable prompt caching" in result[0]["description"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_tool_specific_cache_advice_fires_aider(engine) -> None:
    rule = make_rule("DR-P0-CA06")
    rule_map = {"DR-P0-CA06": rule}
    rows = [("aider", 8, 300.0, 22000.0, 1.8)]

    with patch(P0, return_value=make_ch_result(rows)):
        result = await engine._detect_tool_specific_cache_advice(WS, START, END, rule_map)

    assert len(result) == 1
    assert "--cache-prompts" in result[0]["description"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_tool_specific_cache_advice_missing_rule(engine) -> None:
    result = await engine._detect_tool_specific_cache_advice(WS, START, END, {})
    assert result == []
