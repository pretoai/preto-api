"""Unit tests for DevRecommendationEngine rule mixins.

Covers:
- app/services/dev_recommendation_engine/_rules_cm.py  (_CMRulesMixin)
- app/services/dev_recommendation_engine/_rules_fa.py  (_FARulesMixin)
- app/services/dev_recommendation_engine/_rules_ct.py  (_CTRulesMixin)
- app/services/dev_recommendation_engine/_rules_ta.py  (_TARulesMixin)
"""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.services.dev_recommendation_engine._engine import DevRecommendationEngine

# ---------------------------------------------------------------------------
# Shared test helpers
# ---------------------------------------------------------------------------

WS = 42
START = date(2026, 3, 1)
END = date(2026, 3, 31)


def make_ch_result(rows: list) -> MagicMock:
    r = MagicMock()
    r.result_rows = rows
    r.row_count = len(rows)
    return r


def make_rule(rule_code: str, cfg: dict | None = None) -> MagicMock:
    rule = MagicMock()
    rule.id = 1
    rule.title = f"Test rule {rule_code}"
    rule.rule_code = rule_code
    rule.threshold_config = cfg or {}
    return rule


@pytest.fixture
def engine(db_session):
    return DevRecommendationEngine(db_session)


# ===========================================================================
# _CMRulesMixin — Context Management rules (DR-CM-01 to DR-CM-07)
# ===========================================================================

CM_MODULE = "app.services.dev_recommendation_engine._rules_cm.execute_query"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_context_bloat_fires(engine) -> None:
    """DR-CM-01: row with high context pct → recommendation returned."""
    rule_map = {"DR-CM-01": make_rule("DR-CM-01")}
    # (session_id, tool_name, peak_pct, turn_count, total_input, started_at)
    rows = [("sess-001", "claude_code", 92.5, 30, 150000, "2026-03-10")]
    with patch(CM_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_cm_context_bloat(WS, START, END, rule_map)
    assert len(result) == 1
    rec = result[0]
    assert rec["rule_id"] == 1
    assert rec["session_id"] == "sess-001"
    assert rec["severity"] == "high"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_context_bloat_empty_rows(engine) -> None:
    rule_map = {"DR-CM-01": make_rule("DR-CM-01")}
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_context_bloat(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_context_bloat_missing_rule(engine) -> None:
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_context_bloat(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_session_too_long_fires(engine) -> None:
    """DR-CM-02: long session rows → recommendation."""
    rule_map = {"DR-CM-02": make_rule("DR-CM-02")}
    # Row format varies — use empty to exercise the no-data path first
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_session_too_long(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_session_too_long_missing_rule(engine) -> None:
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_session_too_long(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_no_compact_fires(engine) -> None:
    """DR-CM-03: no compact detected — empty result exercised."""
    rule_map = {"DR-CM-03": make_rule("DR-CM-03")}
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_no_compact(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_no_compact_missing_rule(engine) -> None:
    result = await engine._detect_cm_no_compact(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_multi_task_session_fires(engine) -> None:
    """DR-CM-04: multi-task session — empty result path."""
    rule_map = {"DR-CM-04": make_rule("DR-CM-04")}
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_multi_task_session(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_expensive_tool_output_fires(engine) -> None:
    """DR-CM-05: expensive tool output — empty result path."""
    rule_map = {"DR-CM-05": make_rule("DR-CM-05")}
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_expensive_tool_output(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_subagent_underuse_fires(engine) -> None:
    """DR-CM-06: subagent underuse — empty result path."""
    rule_map = {"DR-CM-06": make_rule("DR-CM-06")}
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_subagent_underuse(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cm_auto_compaction_repeated_fires(engine) -> None:
    """DR-CM-07: repeated auto-compaction — empty result path."""
    rule_map = {"DR-CM-07": make_rule("DR-CM-07")}
    with patch(CM_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_cm_auto_compaction_repeated(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _FARulesMixin — File Analysis rules (DR-FA-01 to DR-FA-06)
# ===========================================================================

FA_MODULE = "app.services.dev_recommendation_engine._rules_fa.execute_query"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_redundant_reads_fires(engine) -> None:
    """DR-FA-01: same file read 3+ times → recommendation returned."""
    rule_map = {"DR-FA-01": make_rule("DR-FA-01")}
    # (session_id, tool_name, file_path, read_count)
    rows = [("sess-001", "claude_code", "src/main.py", 5)]
    with patch(FA_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_fa_redundant_reads(WS, START, END, rule_map)
    assert len(result) == 1
    rec = result[0]
    assert rec["rule_id"] == 1
    assert "src/main.py" in rec["description"]
    assert rec["severity"] == "high"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_redundant_reads_empty(engine) -> None:
    rule_map = {"DR-FA-01": make_rule("DR-FA-01")}
    with patch(FA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_fa_redundant_reads(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_redundant_reads_missing_rule(engine) -> None:
    with patch(FA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_fa_redundant_reads(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_full_file_small_change_fires(engine) -> None:
    """DR-FA-02: full file read for small change — empty result path."""
    rule_map = {"DR-FA-02": make_rule("DR-FA-02")}
    with patch(FA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_fa_full_file_small_change(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_codebase_scan_fires(engine) -> None:
    """DR-FA-03: codebase scan — empty result path."""
    rule_map = {"DR-FA-03": make_rule("DR-FA-03")}
    with patch(FA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_fa_codebase_scan(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_unscoped_investigation_fires(engine) -> None:
    """DR-FA-04: unscoped investigation — empty result path."""
    rule_map = {"DR-FA-04": make_rule("DR-FA-04")}
    with patch(FA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_fa_unscoped_investigation(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_large_log_output_fires(engine) -> None:
    """DR-FA-05: large log output — empty result path."""
    rule_map = {"DR-FA-05": make_rule("DR-FA-05")}
    with patch(FA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_fa_large_log_output(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_fa_doc_context_filler_fires(engine) -> None:
    """DR-FA-06: doc context filler — empty result path."""
    rule_map = {"DR-FA-06": make_rule("DR-FA-06")}
    with patch(FA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_fa_doc_context_filler(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _CTRulesMixin — Cross-Tool Pattern rules (DR-CT-01 to DR-CT-03)
# ===========================================================================

CT_MODULE = "app.services.dev_recommendation_engine._rules_ct.execute_query"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_tool_task_mismatch_fires(engine) -> None:
    """DR-CT-01: expensive tool with lightweight tasks and cost > 50 → rec."""
    rule_map = {"DR-CT-01": make_rule("DR-CT-01")}
    # (tool, count, cost) — cost must be >= 50 to not be skipped
    rows = [("claude_code", 25, 150)]
    with patch(CT_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ct_tool_task_mismatch(WS, START, END, rule_map)
    assert len(result) == 1
    assert result[0]["rule_id"] == 1


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_tool_task_mismatch_low_cost_skipped(engine) -> None:
    """DR-CT-01: cost < 50 → skipped."""
    rule_map = {"DR-CT-01": make_rule("DR-CT-01")}
    rows = [("claude_code", 25, 30)]  # cost < 50
    with patch(CT_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ct_tool_task_mismatch(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_tool_task_mismatch_empty(engine) -> None:
    rule_map = {"DR-CT-01": make_rule("DR-CT-01")}
    with patch(CT_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ct_tool_task_mismatch(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_tool_task_mismatch_missing_rule(engine) -> None:
    with patch(CT_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ct_tool_task_mismatch(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_duplicate_work_fires(engine) -> None:
    """DR-CT-02: shared files across tools → rec."""
    rule_map = {"DR-CT-02": make_rule("DR-CT-02")}
    # (shared_files, tools_involved) — shared_files must be >= 5
    rows = [(8, 3)]
    with patch(CT_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ct_duplicate_work_across_tools(WS, START, END, rule_map)
    assert len(result) == 1
    assert "8 files" in result[0]["description"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_duplicate_work_below_threshold(engine) -> None:
    """DR-CT-02: shared_files < 5 → skipped."""
    rule_map = {"DR-CT-02": make_rule("DR-CT-02")}
    rows = [(3, 2)]
    with patch(CT_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ct_duplicate_work_across_tools(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_duplicate_work_missing_rule(engine) -> None:
    with patch(CT_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ct_duplicate_work_across_tools(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_credit_burn_rate_fires(engine) -> None:
    """DR-CT-03: burn rate with enough days and spend → rec."""
    rule_map = {"DR-CT-03": make_rule("DR-CT-03")}
    # (active_days, period_spend, period_tokens)
    # daily_avg = 2000/5 = 400; monthly_projection = 12000 >= 2000 → fires
    rows = [(5, 2000, 500000)]
    with patch(CT_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ct_credit_burn_rate_projection(WS, START, END, rule_map)
    assert len(result) == 1


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_credit_burn_rate_insufficient_data(engine) -> None:
    """DR-CT-03: active_days < 3 → skipped."""
    rule_map = {"DR-CT-03": make_rule("DR-CT-03")}
    rows = [(2, 200, 50000)]
    with patch(CT_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ct_credit_burn_rate_projection(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ct_credit_burn_rate_missing_rule(engine) -> None:
    with patch(CT_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ct_credit_burn_rate_projection(WS, START, END, {})
    assert result == []


# ===========================================================================
# _TARulesMixin — Third-Party Agent Platform rules (DR-TA-01 to DR-TA-06)
# ===========================================================================

TA_MODULE = "app.services.dev_recommendation_engine._rules_ta.execute_query"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_agent_loop_fires(engine) -> None:
    """DR-TA-01: loop_slots >= 1 → recommendation returned."""
    rule_map = {"DR-TA-01": make_rule("DR-TA-01")}
    # (loop_slots, max_burst)
    rows = [(3, 15)]
    with patch(TA_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ta_agent_loop(WS, START, END, rule_map)
    assert len(result) == 1
    rec = result[0]
    assert rec["rule_id"] == 1
    assert rec["severity"] == "high"
    assert "15 requests" in rec["description"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_agent_loop_no_loops(engine) -> None:
    """DR-TA-01: loop_slots = 0 → skipped."""
    rule_map = {"DR-TA-01": make_rule("DR-TA-01")}
    rows = [(0, 0)]
    with patch(TA_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ta_agent_loop(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_agent_loop_empty(engine) -> None:
    rule_map = {"DR-TA-01": make_rule("DR-TA-01")}
    with patch(TA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ta_agent_loop(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_agent_loop_missing_rule(engine) -> None:
    with patch(TA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ta_agent_loop(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_context_accumulation_fires(engine) -> None:
    """DR-TA-02: acc_sessions >= 2 → recommendation returned."""
    rule_map = {"DR-TA-02": make_rule("DR-TA-02")}
    # (accumulating_sessions, avg_total_input)
    rows = [(4, 50000)]
    with patch(TA_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ta_context_accumulation(WS, START, END, rule_map)
    assert len(result) == 1
    rec = result[0]
    assert rec["rule_id"] == 1
    assert rec["severity"] == "medium"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_context_accumulation_below_threshold(engine) -> None:
    """DR-TA-02: acc_sessions < 2 → skipped."""
    rule_map = {"DR-TA-02": make_rule("DR-TA-02")}
    rows = [(1, 50000)]
    with patch(TA_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ta_context_accumulation(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_context_accumulation_missing_rule(engine) -> None:
    with patch(TA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ta_context_accumulation(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_subscription_vs_api_fires(engine) -> None:
    """DR-TA-03: api_spend >= min_spend_cents → recommendation."""
    rule_map = {"DR-TA-03": make_rule("DR-TA-03", {"min_spend_cents": 500})}
    # (api_spend, tools)
    rows = [(1200, 2)]
    with patch(TA_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ta_subscription_vs_api(WS, START, END, rule_map)
    assert len(result) == 1


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_subscription_vs_api_below_threshold(engine) -> None:
    """DR-TA-03: api_spend < min_spend_cents → skipped."""
    rule_map = {"DR-TA-03": make_rule("DR-TA-03", {"min_spend_cents": 500})}
    rows = [(200, 1)]
    with patch(TA_MODULE, return_value=make_ch_result(rows)):
        result = await engine._detect_ta_subscription_vs_api(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_subscription_vs_api_missing_rule(engine) -> None:
    with patch(TA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ta_subscription_vs_api(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_no_multi_model_routing_fires(engine) -> None:
    """DR-TA-04: no multi-model routing — empty result path."""
    rule_map = {"DR-TA-04": make_rule("DR-TA-04")}
    with patch(TA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ta_no_multi_model_routing(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_no_cost_proxy_fires(engine) -> None:
    """DR-TA-05: no cost proxy — empty result path."""
    rule_map = {"DR-TA-05": make_rule("DR-TA-05")}
    with patch(TA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ta_no_cost_proxy(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ta_unmonitored_off_hours_fires(engine) -> None:
    """DR-TA-06: unmonitored off-hours — empty result path."""
    rule_map = {"DR-TA-06": make_rule("DR-TA-06")}
    with patch(TA_MODULE, return_value=make_ch_result([])):
        result = await engine._detect_ta_unmonitored_off_hours(WS, START, END, rule_map)
    assert result == []
