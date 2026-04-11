"""Session Workflow rules — P1 nightly (DR-SW-01..04)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _SWRulesMixin:
    """Session Workflow detection rules (DR-SW-01..04)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    # ------------------------------------------------------------------
    # DR-SW-01 — Rule 33: Plan Mode Underuse
    # ------------------------------------------------------------------

    async def _detect_sw_plan_mode_underuse(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-SW-01 (nightly): Exploration-heavy sessions (many reads, little output, many turns)."""
        rule = rule_map.get("DR-SW-01")
        if not rule:
            return []
        min_reads = rule.threshold_config.get("min_file_reads", 10)
        max_output = rule.threshold_config.get("max_output_tokens", 2000)
        min_turns = rule.threshold_config.get("min_turns", 5)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS exploration_sessions
                FROM (
                    SELECT session_id,
                           sum(arrayLength(files_read)) AS total_reads,
                           sum(completion_tokens) AS total_output,
                           count() AS turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING total_reads > {min_reads:UInt32}
                       AND total_output < {max_output:UInt32}
                       AND turns > {min_turns:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_reads": min_reads, "max_output": max_output, "min_turns": min_turns},
            )
            for row in rows.result_rows:
                exploration_sessions = int(row[0] or 0)
                if exploration_sessions < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{exploration_sessions} sessions this week were exploration-heavy "
                        f"(10+ file reads, <2K output tokens). "
                        f"Plan mode (Shift+Tab) lets Claude explore and propose an approach "
                        f"without executing — catching expensive mistakes before they happen. "
                        f"Start complex tasks with: \"Plan how to implement X — don't write code yet.\""
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": exploration_sessions * 10,
                    "estimated_savings_label": "Use Plan mode to review approach before expensive execution",
                    "evidence": {
                        "exploration_sessions": exploration_sessions,
                        "min_file_reads": min_reads,
                        "max_output_tokens": max_output,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("SW-01 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-SW-02 — Rule 34: Missing --max-turns for Automation
    # ------------------------------------------------------------------

    async def _detect_sw_no_max_turns_automation(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-SW-02 (nightly): Automated sessions (25+ turns, no pauses) without turn limits."""
        rule = rule_map.get("DR-SW-02")
        if not rule:
            return []
        min_turns = rule.threshold_config.get("min_turns", 25)
        max_gap_sec = rule.threshold_config.get("max_gap_seconds", 30)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS auto_sessions, avg(turns) AS avg_turns
                FROM (
                    SELECT session_id, count() AS turns,
                           max(dateDiff('second',
                               lagInFrame(timestamp, 1, timestamp) OVER (
                                   PARTITION BY session_id ORDER BY turn_number),
                               timestamp)) AS max_gap_sec
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING turns > {min_turns:UInt32} AND max_gap_sec < {max_gap:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_turns": min_turns, "max_gap": max_gap_sec},
            )
            for row in rows.result_rows:
                auto_sessions, avg_turns = int(row[0] or 0), int(row[1] or 0)
                if auto_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{auto_sessions} sessions this week appear automated "
                        f"({avg_turns} turns avg, no pauses). "
                        f"Automated sessions without --max-turns can run indefinitely. "
                        f"Always set safeguards: claude --max-turns 10 --timeout-minutes 30 \"task\""
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": auto_sessions * 20,
                    "estimated_savings_label": "Add --max-turns to prevent runaway automated sessions",
                    "evidence": {"automated_sessions": auto_sessions, "avg_turns": avg_turns},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("SW-02 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-SW-03 — Rule 35: Verbose Output Not Suppressed
    # ------------------------------------------------------------------

    async def _detect_sw_verbose_output(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-SW-03 (nightly): Sessions where output consistently exceeds input by 2.5x+."""
        rule = rule_map.get("DR-SW-03")
        if not rule:
            return []
        min_ratio = rule.threshold_config.get("min_output_ratio", 2.5)
        min_output = rule.threshold_config.get("min_total_output", 10000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS verbose_sessions,
                       sum(total_output) AS total_excess_tokens
                FROM (
                    SELECT session_id,
                           sum(completion_tokens) AS total_output,
                           sum(prompt_tokens) AS total_input,
                           total_output / nullIf(total_input, 0) AS ratio
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING ratio > {min_ratio:Float32} AND total_output > {min_output:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_ratio": min_ratio, "min_output": min_output},
            )
            for row in rows.result_rows:
                verbose_sessions, excess_tokens = int(row[0] or 0), int(row[1] or 0)
                if verbose_sessions < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{verbose_sessions} sessions had very verbose output "
                        f"(output > {min_ratio}x input tokens). "
                        f"Claude defaults to thorough explanations — when shipping, not learning, "
                        f"this is wasted tokens. Add to your prompts: "
                        f"\"Just the code, no explanation\" or add to CLAUDE.md: "
                        f"\"Default to concise responses.\""
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(excess_tokens * 0.00015 * 0.5),
                    "estimated_savings_label": "Suppress verbose output to reduce completion token costs",
                    "evidence": {
                        "verbose_sessions": verbose_sessions,
                        "excess_output_tokens": excess_tokens,
                        "output_ratio_threshold": min_ratio,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("SW-03 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-SW-04 — Rule 48: No Session Handoff Notes
    # ------------------------------------------------------------------

    async def _detect_sw_no_session_handoff(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-SW-04 (nightly): Long session followed within 2h by heavy-startup new session."""
        rule = rule_map.get("DR-SW-04")
        if not rule:
            return []
        min_prev_turns = rule.threshold_config.get("min_prev_turns", 15)
        max_gap_hours = rule.threshold_config.get("max_gap_hours", 2)
        min_startup = rule.threshold_config.get("min_next_startup_tokens", 10000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                WITH sessions AS (
                    SELECT session_id,
                           anyLast(project_hash) AS project_hash,
                           min(timestamp) AS started_at,
                           max(timestamp) AS ended_at,
                           count() AS total_turns,
                           anyIf(prompt_tokens, turn_number = 1) AS startup_tokens
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {{start_date:Date}}
                    GROUP BY session_id
                )
                SELECT count() AS restart_count
                FROM sessions s1
                JOIN sessions s2
                    ON s1.project_hash = s2.project_hash
                   AND s2.started_at > s1.ended_at
                   AND s2.started_at < s1.ended_at + INTERVAL {max_gap_hours} HOUR
                WHERE s1.total_turns > {{min_turns:UInt32}}
                  AND s2.startup_tokens > {{min_startup:UInt32}}
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_turns": min_prev_turns, "min_startup": min_startup},
            )
            for row in rows.result_rows:
                restart_count = int(row[0] or 0)
                if restart_count < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"You restarted {restart_count} sessions this week without handoff notes — "
                        f"each new session started with heavy file re-reading (10K+ tokens). "
                        f"Before ending a long session: /compact Focus on code changes and current state, "
                        f"or save: \"Write a brief progress.md with what we've done and what's next\"."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": restart_count * 15,
                    "estimated_savings_label": "Handoff notes eliminate per-session re-orientation overhead",
                    "evidence": {
                        "sessions_without_handoff": restart_count,
                        "min_prev_turns": min_prev_turns,
                        "max_gap_hours": max_gap_hours,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("SW-04 detection failed: %s", exc)
        return recs
