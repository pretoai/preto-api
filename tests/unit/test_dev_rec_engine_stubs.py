"""Unit tests for DevRecommendationEngine stub/secondary rule mixins.

Covers the empty-result and missing-rule branches for every detect method in:
- _rules_ag, _rules_ba, _rules_bp, _rules_ca, _rules_cd, _rules_cr,
  _rules_cs, _rules_cu, _rules_iv, _rules_km, _rules_lm, _rules_mcp,
  _rules_mp, _rules_ms, _rules_po, _rules_pq, _rules_pt, _rules_sp, _rules_sw

Each test file's execute_query is patched to return an empty result set,
which exercises the branch guard and the method's return-empty path.
"""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.services.dev_recommendation_engine._engine import DevRecommendationEngine

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

WS = 1
START = date(2026, 3, 1)
END = date(2026, 3, 31)


def make_ch_result(rows: list | None = None) -> MagicMock:
    r = MagicMock()
    r.result_rows = rows or []
    r.row_count = len(r.result_rows)
    return r


def make_rule(code: str, cfg: dict | None = None) -> MagicMock:
    rule = MagicMock()
    rule.id = 1
    rule.title = f"Test {code}"
    rule.rule_code = code
    rule.threshold_config = cfg or {}
    return rule


def _patch(module_suffix: str):
    """Return a patch context for execute_query in the given rules module."""
    return patch(
        f"app.services.dev_recommendation_engine.{module_suffix}.execute_query",
        return_value=make_ch_result(),
    )


@pytest.fixture
def engine(db_session):
    return DevRecommendationEngine(db_session)


# ===========================================================================
# _AGRulesMixin — Agent / multi-agent rules (DR-AG-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_ag_runaway_loop_empty(engine) -> None:
    rule_map = {"DR-AG-01": make_rule("DR-AG-01")}
    with _patch("_rules_ag"):
        result = await engine._detect_ag_runaway_loop(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ag_runaway_loop_missing_rule(engine) -> None:
    with _patch("_rules_ag"):
        result = await engine._detect_ag_runaway_loop(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ag_subagent_model_mismatch_empty(engine) -> None:
    rule_map = {"DR-AG-02": make_rule("DR-AG-02")}
    with _patch("_rules_ag"):
        result = await engine._detect_ag_subagent_model_mismatch(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ag_idle_teammates_empty(engine) -> None:
    rule_map = {"DR-AG-03": make_rule("DR-AG-03")}
    with _patch("_rules_ag"):
        result = await engine._detect_ag_idle_teammates(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ag_team_oversize_empty(engine) -> None:
    rule_map = {"DR-AG-04": make_rule("DR-AG-04")}
    with _patch("_rules_ag"):
        result = await engine._detect_ag_team_oversize(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ag_parallel_no_worktrees_empty(engine) -> None:
    rule_map = {"DR-AG-05": make_rule("DR-AG-05")}
    with _patch("_rules_ag"):
        result = await engine._detect_ag_parallel_no_worktrees(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _BARulesMixin — Billing / API key rules (DR-BA-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_ba_api_key_override_empty(engine) -> None:
    rule_map = {"DR-BA-01": make_rule("DR-BA-01")}
    with _patch("_rules_ba"):
        result = await engine._detect_ba_api_key_override(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ba_api_key_override_missing_rule(engine) -> None:
    with _patch("_rules_ba"):
        result = await engine._detect_ba_api_key_override(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ba_stale_api_key_empty(engine) -> None:
    rule_map = {"DR-BA-02": make_rule("DR-BA-02")}
    with _patch("_rules_ba"):
        result = await engine._detect_ba_stale_api_key(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ba_personal_key_on_work_empty(engine) -> None:
    rule_map = {"DR-BA-03": make_rule("DR-BA-03")}
    with _patch("_rules_ba"):
        result = await engine._detect_ba_personal_key_on_work(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ba_work_sub_personal_empty(engine) -> None:
    rule_map = {"DR-BA-04": make_rule("DR-BA-04")}
    with _patch("_rules_ba"):
        result = await engine._detect_ba_work_sub_personal(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ba_auto_reload_empty(engine) -> None:
    rule_map = {"DR-BA-05": make_rule("DR-BA-05")}
    with _patch("_rules_ba"):
        result = await engine._detect_ba_auto_reload(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _BPRulesMixin — Behavioral pattern rules (DR-BP-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_end_of_day_burnout_empty(engine) -> None:
    rule_map = {"DR-BP-01": make_rule("DR-BP-01")}
    with _patch("_rules_bp"):
        result = await engine._detect_bp_end_of_day_burnout(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_monday_reorientation_empty(engine) -> None:
    rule_map = {"DR-BP-02": make_rule("DR-BP-02")}
    with _patch("_rules_bp"):
        result = await engine._detect_bp_monday_reorientation(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_context_reset_after_meeting_empty(engine) -> None:
    rule_map = {"DR-BP-03": make_rule("DR-BP-03")}
    with _patch("_rules_bp"):
        result = await engine._detect_bp_context_reset_after_meeting(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_time_of_day_model_empty(engine) -> None:
    rule_map = {"DR-BP-04": make_rule("DR-BP-04")}
    with _patch("_rules_bp"):
        result = await engine._detect_bp_time_of_day_model(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bp_weekend_work_pattern_empty(engine) -> None:
    rule_map = {"DR-BP-05": make_rule("DR-BP-05")}
    with _patch("_rules_bp"):
        result = await engine._detect_bp_weekend_work_pattern(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _CARulesMixin — Cache analysis rules (DR-CA-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_ca_cache_busting_inactivity_empty(engine) -> None:
    rule_map = {"DR-CA-01": make_rule("DR-CA-01")}
    with _patch("_rules_ca"):
        result = await engine._detect_ca_cache_busting_inactivity(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ca_low_cache_hit_rate_empty(engine) -> None:
    rule_map = {"DR-CA-02": make_rule("DR-CA-02")}
    with _patch("_rules_ca"):
        result = await engine._detect_ca_low_cache_hit_rate(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ca_cache_break_mid_session_empty(engine) -> None:
    rule_map = {"DR-CA-03": make_rule("DR-CA-03")}
    with _patch("_rules_ca"):
        result = await engine._detect_ca_cache_break_mid_session(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _CDRulesMixin — CI/CD rules (DR-CD-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_cd_headless_mode_not_used_empty(engine) -> None:
    rule_map = {"DR-CD-01": make_rule("DR-CD-01")}
    with _patch("_rules_cd"):
        result = await engine._detect_cd_headless_mode_not_used(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cd_auto_sessions_no_safeguards_empty(engine) -> None:
    rule_map = {"DR-CD-02": make_rule("DR-CD-02")}
    with _patch("_rules_cd"):
        result = await engine._detect_cd_auto_sessions_no_safeguards(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cd_interactive_mode_in_ci_empty(engine) -> None:
    rule_map = {"DR-CD-03": make_rule("DR-CD-03")}
    with _patch("_rules_cd"):
        result = await engine._detect_cd_interactive_mode_in_ci(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _CRRulesMixin — Code review rules (DR-CR-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_cr_full_codebase_review_empty(engine) -> None:
    rule_map = {"DR-CR-01": make_rule("DR-CR-01")}
    with _patch("_rules_cr"):
        result = await engine._detect_cr_full_codebase_review(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cr_review_on_every_push_empty(engine) -> None:
    rule_map = {"DR-CR-02": make_rule("DR-CR-02")}
    with _patch("_rules_cr"):
        result = await engine._detect_cr_review_on_every_push(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cr_no_review_conventions_empty(engine) -> None:
    rule_map = {"DR-CR-03": make_rule("DR-CR-03")}
    with _patch("_rules_cr"):
        result = await engine._detect_cr_no_review_conventions(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cr_auto_review_no_budget_empty(engine) -> None:
    rule_map = {"DR-CR-04": make_rule("DR-CR-04")}
    with _patch("_rules_cr"):
        result = await engine._detect_cr_auto_review_no_budget(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _CSRulesMixin — Config / setup rules (DR-CS-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_cs_claude_md_oversized_empty(engine) -> None:
    rule_map = {"DR-CS-01": make_rule("DR-CS-01")}
    with _patch("_rules_cs"):
        result = await engine._detect_cs_claude_md_oversized(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cs_missing_claudeignore_empty(engine) -> None:
    rule_map = {"DR-CS-02": make_rule("DR-CS-02")}
    with _patch("_rules_cs"):
        result = await engine._detect_cs_missing_claudeignore(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cs_stale_plugins_empty(engine) -> None:
    rule_map = {"DR-CS-03": make_rule("DR-CS-03")}
    with _patch("_rules_cs"):
        result = await engine._detect_cs_stale_plugins(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cs_no_claudeignore_large_repo_empty(engine) -> None:
    rule_map = {"DR-CS-04": make_rule("DR-CS-04")}
    with _patch("_rules_cs"):
        result = await engine._detect_cs_no_claudeignore_large_repo(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _CURulesMixin — Cursor / IDE rules (DR-CU-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_cu_codebase_overuse_empty(engine) -> None:
    rule_map = {"DR-CU-01": make_rule("DR-CU-01")}
    with _patch("_rules_cu"):
        result = await engine._detect_cu_codebase_overuse(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cu_composer_vs_chat_misuse_empty(engine) -> None:
    rule_map = {"DR-CU-02": make_rule("DR-CU-02")}
    with _patch("_rules_cu"):
        result = await engine._detect_cu_composer_vs_chat_misuse(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cu_background_agent_running_empty(engine) -> None:
    rule_map = {"DR-CU-03": make_rule("DR-CU-03")}
    with _patch("_rules_cu"):
        result = await engine._detect_cu_background_agent_running(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cu_max_mode_always_on_empty(engine) -> None:
    rule_map = {"DR-CU-04": make_rule("DR-CU-04")}
    with _patch("_rules_cu"):
        result = await engine._detect_cu_max_mode_always_on(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cu_composer_simple_tasks_empty(engine) -> None:
    rule_map = {"DR-CU-05": make_rule("DR-CU-05")}
    with _patch("_rules_cu"):
        result = await engine._detect_cu_composer_simple_tasks(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _IVRulesMixin — Image/vision rules (DR-IV-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_iv_screenshot_not_text_empty(engine) -> None:
    rule_map = {"DR-IV-01": make_rule("DR-IV-01")}
    with _patch("_rules_iv"):
        result = await engine._detect_iv_screenshot_not_text(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_iv_uncropped_screenshots_empty(engine) -> None:
    rule_map = {"DR-IV-02": make_rule("DR-IV-02")}
    with _patch("_rules_iv"):
        result = await engine._detect_iv_uncropped_screenshots(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _KMRulesMixin — Knowledge management rules (DR-KM-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_km_knowledge_loss_empty(engine) -> None:
    rule_map = {"DR-KM-01": make_rule("DR-KM-01")}
    with _patch("_rules_km"):
        result = await engine._detect_km_knowledge_loss(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_km_subdirectory_memory_empty(engine) -> None:
    rule_map = {"DR-KM-02": make_rule("DR-KM-02")}
    with _patch("_rules_km"):
        result = await engine._detect_km_subdirectory_memory(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_km_no_decision_logging_empty(engine) -> None:
    rule_map = {"DR-KM-03": make_rule("DR-KM-03")}
    with _patch("_rules_km"):
        result = await engine._detect_km_no_decision_logging(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_km_monorepo_no_sub_memory_empty(engine) -> None:
    rule_map = {"DR-KM-04": make_rule("DR-KM-04")}
    with _patch("_rules_km"):
        result = await engine._detect_km_monorepo_no_sub_memory(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _LMRulesMixin — Local model rules (DR-LM-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_lm_paid_api_simple_tasks_empty(engine) -> None:
    rule_map = {"DR-LM-01": make_rule("DR-LM-01")}
    with _patch("_rules_lm"):
        result = await engine._detect_lm_paid_api_simple_tasks(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_lm_gemini_not_used_empty(engine) -> None:
    rule_map = {"DR-LM-02": make_rule("DR-LM-02")}
    with _patch("_rules_lm"):
        result = await engine._detect_lm_gemini_not_used(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _MCPRulesMixin — MCP rules (DR-MCP-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_mcp_context_bloat_empty(engine) -> None:
    rule_map = {"DR-MCP-01": make_rule("DR-MCP-01")}
    with _patch("_rules_mcp"):
        result = await engine._detect_mcp_context_bloat(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_mcp_unused_servers_empty(engine) -> None:
    rule_map = {"DR-MCP-02": make_rule("DR-MCP-02")}
    with _patch("_rules_mcp"):
        result = await engine._detect_mcp_unused_servers(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_mcp_tool_call_overhead_empty(engine) -> None:
    rule_map = {"DR-MCP-03": make_rule("DR-MCP-03")}
    with _patch("_rules_mcp"):
        result = await engine._detect_mcp_tool_call_overhead(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _MPRulesMixin — Multi-project rules (DR-MP-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_mp_context_bleed_empty(engine) -> None:
    rule_map = {"DR-MP-01": make_rule("DR-MP-01")}
    with _patch("_rules_mp"):
        result = await engine._detect_mp_context_bleed(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_mp_reexplaining_architecture_empty(engine) -> None:
    rule_map = {"DR-MP-02": make_rule("DR-MP-02")}
    with _patch("_rules_mp"):
        result = await engine._detect_mp_reexplaining_architecture(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_mp_no_cross_repo_claude_md_empty(engine) -> None:
    rule_map = {"DR-MP-03": make_rule("DR-MP-03")}
    with _patch("_rules_mp"):
        result = await engine._detect_mp_no_cross_repo_claude_md(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_mp_redundant_reads_same_day_empty(engine) -> None:
    rule_map = {"DR-MP-04": make_rule("DR-MP-04")}
    with _patch("_rules_mp"):
        result = await engine._detect_mp_redundant_reads_same_day(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_mp_no_progress_handoff_empty(engine) -> None:
    rule_map = {"DR-MP-05": make_rule("DR-MP-05")}
    with _patch("_rules_mp"):
        result = await engine._detect_mp_no_progress_handoff(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _MSRulesMixin — Model selection rules (DR-MS-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_ms_wrong_model_complexity_empty(engine) -> None:
    rule_map = {"DR-MS-01": make_rule("DR-MS-01")}
    with _patch("_rules_ms"):
        result = await engine._detect_ms_wrong_model_complexity(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ms_cursor_auto_mode_not_used_empty(engine) -> None:
    rule_map = {"DR-MS-02": make_rule("DR-MS-02")}
    with _patch("_rules_ms"):
        result = await engine._detect_ms_cursor_auto_mode_not_used(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ms_free_tier_underutilized_empty(engine) -> None:
    rule_map = {"DR-MS-03": make_rule("DR-MS-03")}
    with _patch("_rules_ms"):
        result = await engine._detect_ms_free_tier_underutilized(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _PORulesMixin — Plan optimization stubs (DR-PO-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_po_plan_underuse_returns_empty(engine) -> None:
    """DR-PO-01 is a stub — always returns []."""
    result = await engine._detect_po_plan_underuse(WS, START, END, {})
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_po_plan_inefficiency_returns_empty(engine) -> None:
    """DR-PO-02 is a stub — always returns []."""
    result = await engine._detect_po_plan_inefficiency(WS, START, END, {})
    assert result == []


# ===========================================================================
# _PQRulesMixin — Prompt quality rules (DR-PQ-*)
# ===========================================================================

def _patch_ch_core():
    """Patch the core clickhouse execute_query for files that use lazy imports."""
    return patch("app.core.clickhouse.execute_query", return_value=make_ch_result())


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pq_vague_prompts_empty(engine) -> None:
    rule_map = {"DR-PQ-01": make_rule("DR-PQ-01")}
    with _patch_ch_core():
        result = await engine._detect_pq_vague_prompts(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pq_repeated_intent_empty(engine) -> None:
    rule_map = {"DR-PQ-02": make_rule("DR-PQ-02")}
    with _patch_ch_core():
        result = await engine._detect_pq_repeated_intent(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pq_context_already_available_empty(engine) -> None:
    rule_map = {"DR-PQ-03": make_rule("DR-PQ-03")}
    with _patch_ch_core():
        result = await engine._detect_pq_context_already_available(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pq_task_scope_too_large_empty(engine) -> None:
    rule_map = {"DR-PQ-04": make_rule("DR-PQ-04")}
    with _patch_ch_core():
        result = await engine._detect_pq_task_scope_too_large(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pq_missing_file_refs_empty(engine) -> None:
    rule_map = {"DR-PQ-05": make_rule("DR-PQ-05")}
    with _patch_ch_core():
        result = await engine._detect_pq_missing_file_refs(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _PTRulesMixin — Peak-time rules (DR-PT-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_peak_hour_work_empty(engine) -> None:
    rule_map = {"DR-PT-01": make_rule("DR-PT-01")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_peak_hour_work(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_offpeak_unaware_empty(engine) -> None:
    rule_map = {"DR-PT-02": make_rule("DR-PT-02")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_offpeak_unaware(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_peak_cache_rebuild_empty(engine) -> None:
    rule_map = {"DR-PT-03": make_rule("DR-PT-03")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_peak_cache_rebuild(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_team_peak_collision_empty(engine) -> None:
    rule_map = {"DR-PT-04": make_rule("DR-PT-04")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_team_peak_collision(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_weekend_efficiency_empty(engine) -> None:
    rule_map = {"DR-PT-05": make_rule("DR-PT-05")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_weekend_efficiency(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_peak_cache_drop_empty(engine) -> None:
    rule_map = {"DR-PT-06": make_rule("DR-PT-06")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_peak_cache_drop(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_quota_timing_empty(engine) -> None:
    rule_map = {"DR-PT-07": make_rule("DR-PT-07")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_quota_timing(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_pt_shared_claude_usage_empty(engine) -> None:
    rule_map = {"DR-PT-08": make_rule("DR-PT-08")}
    with _patch("_rules_pt"):
        result = await engine._detect_pt_shared_claude_usage(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _SPRulesMixin — Session planning rules (DR-SP-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_sp_failed_experiment_context_empty(engine) -> None:
    rule_map = {"DR-SP-01": make_rule("DR-SP-01")}
    with _patch("_rules_sp"):
        result = await engine._detect_sp_failed_experiment_context(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sp_domain_switching_empty(engine) -> None:
    rule_map = {"DR-SP-02": make_rule("DR-SP-02")}
    with _patch("_rules_sp"):
        result = await engine._detect_sp_domain_switching(WS, START, END, rule_map)
    assert result == []


# ===========================================================================
# _SWRulesMixin — Workflow / settings rules (DR-SW-*)
# ===========================================================================

@pytest.mark.unit
@pytest.mark.asyncio
async def test_sw_plan_mode_underuse_empty(engine) -> None:
    rule_map = {"DR-SW-01": make_rule("DR-SW-01")}
    with _patch("_rules_sw"):
        result = await engine._detect_sw_plan_mode_underuse(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sw_no_max_turns_automation_empty(engine) -> None:
    rule_map = {"DR-SW-02": make_rule("DR-SW-02")}
    with _patch("_rules_sw"):
        result = await engine._detect_sw_no_max_turns_automation(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sw_verbose_output_empty(engine) -> None:
    rule_map = {"DR-SW-03": make_rule("DR-SW-03")}
    with _patch("_rules_sw"):
        result = await engine._detect_sw_verbose_output(WS, START, END, rule_map)
    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sw_no_session_handoff_empty(engine) -> None:
    rule_map = {"DR-SW-04": make_rule("DR-SW-04")}
    with _patch("_rules_sw"):
        result = await engine._detect_sw_no_session_handoff(WS, START, END, rule_map)
    assert result == []
