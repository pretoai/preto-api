"""DevRecommendationEngine — core class, entry point, and upsert logic."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dev_recommendation import DevRecommendation
from app.models.dev_recommendation_rule import DevRecommendationRule

from ._helpers import _HelpersMixin
from ._rules_ag import _AGRulesMixin
from ._rules_ba import _BARulesMixin

# P3 mixin
from ._rules_bp import _BPRulesMixin
from ._rules_ca import _CARulesMixin
from ._rules_cd import _CDRulesMixin
from ._rules_cm import _CMRulesMixin

# P2 mixins
from ._rules_cr import _CRRulesMixin
from ._rules_cs import _CSRulesMixin
from ._rules_ct import _CTRulesMixin
from ._rules_cu import _CURulesMixin
from ._rules_fa import _FARulesMixin
from ._rules_iv import _IVRulesMixin
from ._rules_km import _KMRulesMixin
from ._rules_lm import _LMRulesMixin
from ._rules_mcp import _MCPRulesMixin
from ._rules_mp import _MPRulesMixin

# P1 mixins
from ._rules_ms import _MSRulesMixin
from ._rules_p0 import _P0RulesMixin
from ._rules_po import _PORulesMixin
from ._rules_pq import _PQRulesMixin
from ._rules_pt import _PTRulesMixin
from ._rules_sp import _SPRulesMixin
from ._rules_sw import _SWRulesMixin
from ._rules_ta import _TARulesMixin

logger = logging.getLogger(__name__)

MIN_SESSIONS_FOR_RULES = 5


class DevRecommendationEngine(
    # P0 — original + Step-4 rules
    _P0RulesMixin, _CMRulesMixin, _FARulesMixin, _PTRulesMixin, _BARulesMixin,
    # P1 — nightly rules
    _MSRulesMixin, _CARulesMixin, _MCPRulesMixin, _AGRulesMixin,
    _CSRulesMixin, _SWRulesMixin, _MPRulesMixin, _CURulesMixin,
    _PORulesMixin, _CTRulesMixin, _PQRulesMixin, _TARulesMixin,
    # P2 — weekly rules
    _CRRulesMixin, _KMRulesMixin, _SPRulesMixin, _IVRulesMixin,
    _CDRulesMixin, _LMRulesMixin,
    # P3 — monthly rules
    _BPRulesMixin,
    _HelpersMixin,
):
    """Detects credit-waste patterns across developer coding tool sessions."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        # Set by generate_for_workspace when operating in session-end mode.
        # Session-end detection methods filter their ClickHouse queries to these IDs.
        self._active_session_ids: list[str] = []

    # ──────────────────────────────────────────────────────────────────────────
    # Entry point, method categorisers, upsert
    # ──────────────────────────────────────────────────────────────────────────

    async def generate_for_workspace(
        self,
        workspace_id: int,
        user_id: int,
        lookback_days: int = 30,
        *,
        session_end_mode: bool = False,
        session_ids: list[str] | None = None,
        include_p3: bool = False,
    ) -> list[dict[str, Any]]:
        """Run all active rules and return a list of recommendation candidates.

        When session_end_mode=True only the 14 session-end rules run (faster,
        with optional session_id filtering). Background tasks run the full
        P0 + P1 nightly rules, optionally adding P2 weekly (lookback>=14d)
        and P3 monthly behavioral rules (include_p3=True).

        Each candidate matches the DevRecommendation schema and can be upserted
        directly via upsert_recommendations().
        """
        end_date = date.today()
        effective_lookback = min(lookback_days, 7) if session_end_mode else lookback_days
        start_date = end_date - timedelta(days=effective_lookback)

        # Store session_ids for use by individual detection methods
        self._active_session_ids = session_ids or []

        # Load all active rules — method lists control which rules fire at each tier
        result = await self.db.execute(
            select(DevRecommendationRule).where(
                DevRecommendationRule.is_active == True,  # noqa: E712
            )
        )
        rules = result.scalars().all()
        rule_map = {r.rule_code: r for r in rules}

        candidates: list[dict[str, Any]] = []

        if session_end_mode:
            # Only the 14 session-end rules — fast path for real-time firing
            methods_to_run = self._get_session_end_methods()
        else:
            # All original 29 P0 methods + background Step-4/P1/P2/P3 methods
            original_methods = [
                self._detect_session_cost_spike,
                self._detect_cache_write_waste,
                self._detect_context_accumulation_no_cache,
                self._detect_plan_overprovisioned,
                self._detect_quota_burn_rate,
                self._detect_daily_velocity_spike,
                self._detect_quota_rate_limit_hits,
                self._detect_session_abandonment,
                self._detect_session_restart_loop,
                self._detect_frequent_context_resets,
                self._detect_high_files_read_low_output,
                self._detect_same_files_across_sessions,
                self._detect_prompt_cache_miss_after_write,
                self._detect_cache_expiry_churn,
                self._detect_large_context_no_cache,
                self._detect_cache_prefix_too_short,
                self._detect_api_vs_subscription_crossover,
                self._detect_tool_redundancy,
                self._detect_session_sprawl,
                self._detect_off_hours_batch_opportunity,
                self._detect_weekend_burn,
                self._detect_max20_headroom,
                self._detect_context_window_inefficiency,
                self._detect_peak_hour_concentration,
                self._detect_single_tool_dependency,
                self._detect_model_upgrade_opportunity,
                self._detect_aider_edit_inefficiency,
                self._detect_cache_thrash,
                self._detect_tool_specific_cache_advice,
            ]
            background_methods = self._get_background_methods(lookback_days, include_p3=include_p3)
            methods_to_run = original_methods + background_methods

        for method in methods_to_run:
            try:
                found = await method(workspace_id, start_date, end_date, rule_map)
                candidates.extend(found)
            except Exception as exc:
                logger.warning("Dev rule detection %s failed: %s", method.__name__, exc)

        return candidates

    # ──────────────────────────────────────────────────────────────────────────
    # Step-4 rule method categorisation
    # ──────────────────────────────────────────────────────────────────────────


    def _get_session_end_methods(self) -> list:
        """14 session-end rules (DR-CM-01…06, DR-FA-01…05, DR-PT-03, DR-BA-01, DR-BA-06)."""
        return [
            self._detect_cm_context_bloat,
            self._detect_cm_session_too_long,
            self._detect_cm_no_compact,
            self._detect_cm_multi_task_session,
            self._detect_cm_expensive_tool_output,
            self._detect_cm_subagent_underuse,
            self._detect_fa_redundant_reads,
            self._detect_fa_full_file_small_change,
            self._detect_fa_codebase_scan,
            self._detect_fa_unscoped_investigation,
            self._detect_fa_large_log_output,
            self._detect_pt_peak_cache_rebuild,
            self._detect_ba_api_key_override,
            self._detect_ba_project_env_override,
        ]


    def _get_nightly_methods(self) -> list:
        """9 nightly rules (run with 7-day lookback)."""
        return [
            self._detect_cm_auto_compaction_repeated,
            self._detect_fa_doc_context_filler,
            self._detect_pt_peak_hour_work,
            self._detect_pt_peak_cache_drop,
            self._detect_pt_quota_timing,
            self._detect_pt_shared_claude_usage,
            self._detect_ba_stale_api_key,
            self._detect_ba_auto_reload,
            self._detect_ba_multiple_billing_surfaces,
        ]


    def _get_weekly_methods(self) -> list:
        """6 weekly rules (run with 14-30-day lookback)."""
        return [
            self._detect_pt_offpeak_unaware,
            self._detect_pt_weekend_efficiency,
            self._detect_pt_team_peak_collision,
            self._detect_ba_personal_key_on_work,
            self._detect_ba_work_sub_personal,
            self._detect_ba_team_key_no_limits,
        ]


    def _get_p1_nightly_methods(self) -> list:
        """50 P1 nightly rules (priority=1) — all non-Copilot P1 detection methods."""
        return [
            # Model Selection (DR-MS-01..03)
            self._detect_ms_wrong_model_complexity,
            self._detect_ms_cursor_auto_mode_not_used,
            self._detect_ms_free_tier_underutilized,
            # Cache Optimization (DR-CA-01..03)
            self._detect_ca_cache_busting_inactivity,
            self._detect_ca_low_cache_hit_rate,
            self._detect_ca_cache_break_mid_session,
            # MCP Overhead (DR-MCP-01..03)
            self._detect_mcp_context_bloat,
            self._detect_mcp_unused_servers,
            self._detect_mcp_tool_call_overhead,
            # Agent / Multi-Agent (DR-AG-01..05)
            self._detect_ag_runaway_loop,
            self._detect_ag_subagent_model_mismatch,
            self._detect_ag_idle_teammates,
            self._detect_ag_team_oversize,
            self._detect_ag_parallel_no_worktrees,
            # Config & Setup (DR-CS-01..04)
            self._detect_cs_claude_md_oversized,
            self._detect_cs_missing_claudeignore,
            self._detect_cs_stale_plugins,
            self._detect_cs_no_claudeignore_large_repo,
            # Session Workflow (DR-SW-01..04)
            self._detect_sw_plan_mode_underuse,
            self._detect_sw_no_max_turns_automation,
            self._detect_sw_verbose_output,
            self._detect_sw_no_session_handoff,
            # Multi-Project & Cross-Repo (DR-MP-01..06)
            self._detect_mp_context_bleed,
            self._detect_mp_reexplaining_architecture,
            self._detect_mp_no_cross_repo_claude_md,
            self._detect_mp_redundant_reads_same_day,
            self._detect_mp_no_progress_handoff,
            self._detect_mp_global_claude_md_overused,
            # Cursor-Specific (DR-CU-01..06)
            self._detect_cu_codebase_overuse,
            self._detect_cu_composer_vs_chat_misuse,
            self._detect_cu_background_agent_running,
            self._detect_cu_max_mode_always_on,
            self._detect_cu_composer_simple_tasks,
            self._detect_cu_no_spend_limit,
            # Plan Optimization (DR-PO-01..02 — spec TBD, return [] for now)
            self._detect_po_plan_underuse,
            self._detect_po_plan_inefficiency,
            # Cross-Tool Patterns (DR-CT-01..03)
            self._detect_ct_tool_task_mismatch,
            self._detect_ct_duplicate_work_across_tools,
            self._detect_ct_credit_burn_rate_projection,
            # Prompt Quality — opt-in, gated on workspace.log_prompts (DR-PQ-01..05)
            self._detect_pq_vague_prompts,
            self._detect_pq_repeated_intent,
            self._detect_pq_context_already_available,
            self._detect_pq_task_scope_too_large,
            self._detect_pq_missing_file_refs,
            # Third-Party Agent Platforms (DR-TA-01..06)
            self._detect_ta_agent_loop,
            self._detect_ta_context_accumulation,
            self._detect_ta_subscription_vs_api,
            self._detect_ta_no_multi_model_routing,
            self._detect_ta_no_cost_proxy,
            self._detect_ta_unmonitored_off_hours,
            # Copilot stubs (DR-CP-01..07 — is_active=False, always return [])
        ]


    def _get_p2_methods(self) -> list:
        """17 P2 weekly rules (priority=2) — 14-day lookback."""
        return [
            # Code Review (DR-CR-01..04)
            self._detect_cr_full_codebase_review,
            self._detect_cr_review_on_every_push,
            self._detect_cr_no_review_conventions,
            self._detect_cr_auto_review_no_budget,
            # Knowledge Management (DR-KM-01..04)
            self._detect_km_knowledge_loss,
            self._detect_km_subdirectory_memory,
            self._detect_km_no_decision_logging,
            self._detect_km_monorepo_no_sub_memory,
            # Session Persistence (DR-SP-01..02; 57/58 are DR-MP-04/05 in P1)
            self._detect_sp_failed_experiment_context,
            self._detect_sp_domain_switching,
            # Image / Vision (DR-IV-01..02)
            self._detect_iv_screenshot_not_text,
            self._detect_iv_uncropped_screenshots,
            # CI/CD & Automation (DR-CD-01..03)
            self._detect_cd_headless_mode_not_used,
            self._detect_cd_auto_sessions_no_safeguards,
            self._detect_cd_interactive_mode_in_ci,
            # Local Model Fallback (DR-LM-01..02)
            self._detect_lm_paid_api_simple_tasks,
            self._detect_lm_gemini_not_used,
        ]


    def _get_p3_methods(self) -> list:
        """7 P3 monthly behavioral rules (priority=3) — 30-day lookback."""
        return [
            self._detect_bp_end_of_day_burnout,
            self._detect_bp_monday_reorientation,
            self._detect_bp_context_reset_after_meeting,
            self._detect_bp_time_of_day_model,
            self._detect_bp_weekend_work_pattern,
            self._detect_bp_session_duration_sweet_spot,
            self._detect_bp_prompt_length_quality,
        ]


    def _get_background_methods(self, lookback_days: int, include_p3: bool = False) -> list:
        """Return nightly + P1 methods, adding weekly/P2/P3 based on lookback."""
        methods = self._get_nightly_methods() + self._get_p1_nightly_methods()
        if lookback_days >= 14:
            methods = methods + self._get_weekly_methods() + self._get_p2_methods()
        if include_p3:
            methods = methods + self._get_p3_methods()
        return methods

    # ──────────────────────────────────────────────────────────────────────────
    # Shared helper for session_id WHERE clause
    # ──────────────────────────────────────────────────────────────────────────


    async def upsert_recommendations(
        self,
        workspace_id: int,
        user_id: int,
        candidates: list[dict[str, Any]],
    ) -> int:
        """Upsert recommendation candidates into dev_recommendations.

        The partial unique index (workspace_id, rule_id, tool_name) WHERE status IN
        ('active','snoozed') prevents duplicates. We skip insertion when an active
        recommendation for the same rule+tool already exists.

        Returns the number of new recommendations inserted.
        """
        inserted = 0
        for candidate in candidates:
            rule_id = candidate.get("rule_id")
            tool_name = candidate.get("tool_name", "")

            # Check for existing active/snoozed
            existing = await self.db.execute(
                select(DevRecommendation).where(
                    DevRecommendation.workspace_id == workspace_id,
                    DevRecommendation.rule_id == rule_id,
                    DevRecommendation.tool_name == tool_name,
                    DevRecommendation.status.in_(["active", "snoozed"]),
                )
            )
            if existing.scalar_one_or_none() is not None:
                continue

            rec = DevRecommendation(
                workspace_id=workspace_id,
                user_id=user_id,
                rule_id=rule_id,
                tool_name=tool_name,
                session_id=candidate.get("session_id"),
                period_start=candidate.get("period_start", datetime.now(UTC) - timedelta(days=30)),
                period_end=candidate.get("period_end", datetime.now(UTC)),
                title=candidate["title"],
                description=candidate["description"],
                severity=candidate.get("severity", "medium"),
                estimated_savings_cents_monthly=candidate.get("estimated_savings_cents_monthly", 0),
                estimated_savings_label=candidate.get("estimated_savings_label"),
                evidence=candidate.get("evidence", {}),
                status="active",
            )
            self.db.add(rec)
            inserted += 1

        await self.db.flush()
        return inserted

    # ──────────────────────────────────────────────────────────────────────────
    # P0 Cost rules
    # ──────────────────────────────────────────────────────────────────────────

