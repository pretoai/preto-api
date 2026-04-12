"""Fires-path tests for the uncovered _rules_bp.py branches.

Covers _detect_bp_session_duration_sweet_spot and _detect_bp_prompt_length_quality
fires branches (lines 382-539) plus exception-handler paths.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.models.dev_recommendation_rule import DevRecommendationRule
from app.services.dev_recommendation_engine._engine import DevRecommendationEngine

BP = "app.services.dev_recommendation_engine._rules_bp.execute_query"

START = date(2026, 3, 1)
END = date(2026, 3, 31)
WS = 42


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
# DR-BP-06: session_duration_sweet_spot
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_session_duration_sweet_spot_fires(engine) -> None:
    """Two buckets, worst efficiency ≥1.5× best → fires."""
    rule = make_rule("DR-BP-06")
    rule_map = {"DR-BP-06": rule}

    # Query returns ASC by avg_efficiency (lowest = best)
    # best (bucket 0): efficiency=0.02; worst (bucket 60): efficiency=0.05
    # 0.05 >= 0.02 * 1.5 = 0.03 → fires
    rows = [
        (0, 5, 0.02),   # (duration_bucket, sessions, avg_efficiency)
        (60, 4, 0.05),
    ]
    with patch(BP, return_value=make_ch_result(rows)):
        result = await engine._detect_bp_session_duration_sweet_spot(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["optimal_duration_bucket_minutes"] == 0
    assert ev["worst_duration_bucket_minutes"] == 60
    assert ev["efficiency_ratio"] >= 1.5


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_session_duration_sweet_spot_not_enough_buckets(engine) -> None:
    """Only 1 bucket → len(buckets) < 2 → no rec."""
    rule = make_rule("DR-BP-06")
    rule_map = {"DR-BP-06": rule}

    rows = [(0, 5, 0.02)]
    with patch(BP, return_value=make_ch_result(rows)):
        result = await engine._detect_bp_session_duration_sweet_spot(WS, START, END, rule_map)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_session_duration_sweet_spot_ratio_too_low(engine) -> None:
    """worst < best * 1.5 → no rec."""
    rule = make_rule("DR-BP-06")
    rule_map = {"DR-BP-06": rule}

    # 0.025 < 0.02 * 1.5 = 0.03 → doesn't fire
    rows = [
        (0, 5, 0.02),
        (60, 4, 0.025),
    ]
    with patch(BP, return_value=make_ch_result(rows)):
        result = await engine._detect_bp_session_duration_sweet_spot(WS, START, END, rule_map)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_session_duration_sweet_spot_missing_rule(engine) -> None:
    result = await engine._detect_bp_session_duration_sweet_spot(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_session_duration_sweet_spot_exception(engine) -> None:
    rule_map = {"DR-BP-06": make_rule("DR-BP-06")}
    with patch(BP, side_effect=Exception("CH down")):
        result = await engine._detect_bp_session_duration_sweet_spot(WS, START, END, rule_map)
    assert result == []


# ---------------------------------------------------------------------------
# DR-BP-07: prompt_length_quality
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_prompt_length_quality_fires_long_best(engine) -> None:
    """long_eff > medium_eff * 1.2 and best_eff >= worst_eff * 1.3 → fires with 'detailed' label."""
    rule = make_rule("DR-BP-07")
    rule_map = {"DR-BP-07": rule}

    # (short_eff, medium_eff, long_eff, short_sessions, medium_sessions, long_sessions)
    # long_eff=250 > medium_eff=200 * 1.2=240 → best = "detailed", best_eff=250
    # worst_eff = min(80, 200, 250) = 80
    # 250 >= 80 * 1.3=104 → fires
    rows = [(80.0, 200.0, 250.0, 10, 8, 5)]
    with patch(BP, return_value=make_ch_result(rows)):
        result = await engine._detect_bp_prompt_length_quality(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["optimal_bucket"] == "detailed (800+ token)"
    assert ev["long_prompt_avg_output_per_turn"] == 250.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_prompt_length_quality_fires_short_best(engine) -> None:
    """short_eff highest → best = 'short', fires if ratio > 1.3."""
    rule = make_rule("DR-BP-07")
    rule_map = {"DR-BP-07": rule}

    # short=300, medium=120, long=100 → short is best (not long_eff > medium*1.2 since 100 < 144)
    # short_eff > medium_eff AND short_eff > long_eff → best = "short"
    # worst = min(300, 120, 100) = 100; 300 >= 100 * 1.3 = 130 → fires
    rows = [(300.0, 120.0, 100.0, 10, 8, 5)]
    with patch(BP, return_value=make_ch_result(rows)):
        result = await engine._detect_bp_prompt_length_quality(WS, START, END, rule_map)

    assert len(result) == 1
    ev = result[0]["evidence"]
    assert ev["optimal_bucket"] == "short (<200 token)"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_prompt_length_quality_too_few_sessions(engine) -> None:
    """short_sessions < 5 → skipped via continue."""
    rule = make_rule("DR-BP-07")
    rule_map = {"DR-BP-07": rule}

    rows = [(80.0, 200.0, 250.0, 3, 8, 5)]  # short_sessions=3 < 5
    with patch(BP, return_value=make_ch_result(rows)):
        result = await engine._detect_bp_prompt_length_quality(WS, START, END, rule_map)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_prompt_length_quality_ratio_too_low(engine) -> None:
    """best_eff < worst_eff * 1.3 → no rec."""
    rule = make_rule("DR-BP-07")
    rule_map = {"DR-BP-07": rule}

    # worst = min(90, 95, 100) = 90; best ≈ 100; 100 < 90 * 1.3 = 117 → no rec
    rows = [(90.0, 95.0, 100.0, 10, 8, 5)]
    with patch(BP, return_value=make_ch_result(rows)):
        result = await engine._detect_bp_prompt_length_quality(WS, START, END, rule_map)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_prompt_length_quality_missing_rule(engine) -> None:
    result = await engine._detect_bp_prompt_length_quality(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_prompt_length_quality_exception(engine) -> None:
    rule_map = {"DR-BP-07": make_rule("DR-BP-07")}
    with patch(BP, side_effect=Exception("CH error")):
        result = await engine._detect_bp_prompt_length_quality(WS, START, END, rule_map)
    assert result == []


# ---------------------------------------------------------------------------
# Exception-handler paths for p0 (covers except Exception: return [] branches)
# ---------------------------------------------------------------------------

P0 = "app.services.dev_recommendation_engine._rules_p0.execute_query"


@pytest.fixture
def engine_p0(db_session):
    return DevRecommendationEngine(db_session)


def make_rule_p0(code: str) -> MagicMock:
    r = MagicMock(spec=DevRecommendationRule)
    r.id = 1
    r.title = f"Rule {code}"
    r.rule_code = code
    r.threshold_config = {}
    return r


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_cache_write_waste_exception(engine_p0) -> None:
    rule_map = {"DR-P0-C02": make_rule_p0("DR-P0-C02")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_cache_write_waste(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_context_accumulation_exception(engine_p0) -> None:
    rule_map = {"DR-P0-C03": make_rule_p0("DR-P0-C03")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_context_accumulation_no_cache(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_plan_overprovisioned_exception(engine_p0) -> None:
    rule_map = {"DR-P0-C04": make_rule_p0("DR-P0-C04")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_plan_overprovisioned(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_daily_velocity_spike_exception(engine_p0) -> None:
    rule_map = {"DR-P0-Q02": make_rule_p0("DR-P0-Q02")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_daily_velocity_spike(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_quota_rate_limit_hits_exception(engine_p0) -> None:
    rule_map = {"DR-P0-Q05": make_rule_p0("DR-P0-Q05")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_quota_rate_limit_hits(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_session_abandonment_exception(engine_p0) -> None:
    rule_map = {"DR-P0-Q08": make_rule_p0("DR-P0-Q08")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_session_abandonment(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_session_restart_loop_exception(engine_p0) -> None:
    rule_map = {"DR-P0-S01": make_rule_p0("DR-P0-S01")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_session_restart_loop(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_frequent_context_resets_exception(engine_p0) -> None:
    rule_map = {"DR-P0-S02": make_rule_p0("DR-P0-S02")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_frequent_context_resets(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_high_files_read_low_output_exception(engine_p0) -> None:
    rule_map = {"DR-P0-Q07": make_rule_p0("DR-P0-Q07")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_high_files_read_low_output(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_same_files_across_sessions_exception(engine_p0) -> None:
    rule_map = {"DR-P0-S07": make_rule_p0("DR-P0-S07")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_same_files_across_sessions(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_prompt_cache_miss_exception(engine_p0) -> None:
    rule_map = {"DR-P0-CA01": make_rule_p0("DR-P0-CA01")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_prompt_cache_miss_after_write(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_cache_expiry_churn_exception(engine_p0) -> None:
    rule_map = {"DR-P0-CA02": make_rule_p0("DR-P0-CA02")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_cache_expiry_churn(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_large_context_no_cache_exception(engine_p0) -> None:
    rule_map = {"DR-P0-CA03": make_rule_p0("DR-P0-CA03")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_large_context_no_cache(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_p0_cache_prefix_too_short_exception(engine_p0) -> None:
    rule_map = {"DR-P0-CA05": make_rule_p0("DR-P0-CA05")}
    with patch(P0, side_effect=Exception("CH error")):
        result = await engine_p0._detect_cache_prefix_too_short(WS, START, END, rule_map)
    assert result == []
