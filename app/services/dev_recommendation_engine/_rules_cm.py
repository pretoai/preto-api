"""Context management detection methods for DevRecommendationEngine."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)



class _CMRulesMixin:
    """Context management detection rules (DR-CM-01 to DR-CM-07)."""

    db: AsyncSession  # set by DevRecommendationEngine.__init__
    _active_session_ids: list[str]  # set by DevRecommendationEngine.__init__

    # Provided by _HelpersMixin — declared here for type checker awareness
    def _session_id_filter(self) -> str: ...  # type: ignore[empty-body]
    def _make_rec(self, rule: DevRecommendationRule, *, start_date: date, end_date: date, **kwargs: Any) -> dict[str, Any]: ...  # type: ignore[empty-body]

    async def _detect_cm_context_bloat(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CM-01: Context window hit > 80% in a session."""
        rule = rule_map.get("DR-CM-01")
        if not rule:
            return []
        threshold = rule.threshold_config.get("peak_pct_threshold", 80)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id,
                       anyLast(tool_name)               AS tool_name,
                       max(context_window_pct)           AS peak_pct,
                       count()                           AS turn_count,
                       sum(prompt_tokens)                AS total_input,
                       min(timestamp)                    AS started_at
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING peak_pct > {{threshold:Float32}}
                ORDER BY peak_pct DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "threshold": threshold},
            )
            for row in rows.result_rows:
                session_id, tool_name, peak_pct, turn_count, total_input, _started_at = row
                waste_pct = min(int((float(peak_pct) - 80) * 1.5), 30)
                recs.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name or "",
                    "session_id": session_id,
                    "title": rule.title,
                    "description": (
                        f"Context window hit {float(peak_pct):.0f}% in this session "
                        f"({int(turn_count)} turns). Quality degrades above 80% — "
                        f"use /compact after completing each subtask."
                    ),
                    "severity": "high" if float(peak_pct) >= 90 else "medium",
                    "estimated_savings_cents_monthly": waste_pct * 10,
                    "estimated_savings_label": f"~{waste_pct}% of session credits wasted on degraded output",
                    "evidence": {
                        "session_id": session_id, "peak_context_pct": float(peak_pct),
                        "turn_count": int(turn_count), "total_input_tokens": int(total_input),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CM-01 detection failed: %s", exc)
        return recs


    async def _detect_cm_session_too_long(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CM-02: Session > 20 turns OR 2+ auto-compactions."""
        rule = rule_map.get("DR-CM-02")
        if not rule:
            return []
        max_turns = rule.threshold_config.get("max_turns", 20)
        max_comp = rule.threshold_config.get("max_compactions", 2)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id,
                       anyLast(tool_name)                   AS tool_name,
                       count()                              AS turn_count,
                       countIf(is_compaction = 1)           AS compactions,
                       dateDiff('minute', min(timestamp), max(timestamp)) AS duration_min,
                       min(timestamp)                       AS started_at
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING turn_count > {{max_turns:UInt32}} OR compactions >= {{max_comp:UInt32}}
                ORDER BY turn_count DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "max_turns": max_turns, "max_comp": max_comp},
            )
            for row in rows.result_rows:
                sid, tool, turns, comps, dur, _started = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"Session had {int(turns)} turns over {int(dur)} minutes "
                        f"({int(comps)} auto-compactions). Break work into focused sessions — "
                        f"one task per session. Use /clear when switching topics."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": min(int(turns) * 5, 300),
                    "estimated_savings_label": "Break long sessions to save 40-60% per task",
                    "evidence": {"session_id": sid, "turn_count": int(turns),
                                 "compaction_count": int(comps), "duration_minutes": int(dur)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CM-02 detection failed: %s", exc)
        return recs


    async def _detect_cm_no_compact(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CM-03: 15+ turn session, no /compact, context > 60%."""
        rule = rule_map.get("DR-CM-03")
        if not rule:
            return []
        min_turns = rule.threshold_config.get("min_turns", 15)
        ctx_pct = rule.threshold_config.get("context_pct_threshold", 60)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       count() AS turns, max(context_window_pct) AS peak_pct
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING turns > {{min_turns:UInt32}}
                   AND countIf(is_compaction = 1) = 0
                   AND peak_pct > {{ctx_pct:Float32}}
                ORDER BY turns DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_turns": min_turns, "ctx_pct": ctx_pct},
            )
            for row in rows.result_rows:
                sid, tool, turns, peak = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"{int(turns)}-turn session with no /compact used "
                        f"(context at {float(peak):.0f}%). Run /compact after each "
                        f"completed subtask to keep context lean and output quality high."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": 150,
                    "estimated_savings_label": "Proactive /compact saves ~25-35% credits in long sessions",
                    "evidence": {"session_id": sid, "turn_count": int(turns),
                                 "peak_context_pct": float(peak)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CM-03 detection failed: %s", exc)
        return recs


    async def _detect_cm_multi_task_session(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CM-04: Session touches files in 3+ distinct directory trees."""
        rule = rule_map.get("DR-CM-04")
        if not rule:
            return []
        min_dirs = rule.threshold_config.get("min_distinct_dirs", 3)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            # Use ARRAY JOIN to properly unnest files_read per row before aggregating.
            # arrayJoin() inside uniqExact() does NOT expand the array — it only returns
            # the first element. ARRAY JOIN clause is the correct ClickHouse pattern.
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       uniqExact(path_prefix) AS distinct_dirs
                FROM (
                    SELECT session_id, tool_name,
                           arrayStringConcat(
                               arraySlice(splitByChar('/', f), 1, 2), '/'
                           ) AS path_prefix
                    FROM llm_requests
                    ARRAY JOIN files_read AS f
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {{start_date:Date}}
                      AND length(files_read) > 0
                      AND f != ''
                      {sf}
                )
                GROUP BY session_id
                HAVING distinct_dirs >= {{min_dirs:UInt32}}
                ORDER BY distinct_dirs DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_dirs": min_dirs},
            )
            for row in rows.result_rows:
                sid, tool, dirs = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"This session touched {int(dirs)} different areas of your codebase. "
                        f"Multi-task sessions cost 30-50% more than focused sessions. "
                        f"Use /clear between unrelated tasks or start a new session."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": 200,
                    "estimated_savings_label": "Focused sessions save 30-50% vs multi-task sessions",
                    "evidence": {"session_id": sid, "distinct_directory_trees": int(dirs)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CM-04 detection failed: %s", exc)
        return recs


    async def _detect_cm_expensive_tool_output(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CM-05: A single turn added 5K+ tokens (large tool output in context)."""
        rule = rule_map.get("DR-CM-05")
        if not rule:
            return []
        delta_threshold = rule.threshold_config.get("token_delta_threshold", 5000)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            # Use window function to find turns with large token jumps
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       argMax(session_turn_number, token_delta) AS worst_turn,
                       max(token_delta) AS max_delta
                FROM (
                    SELECT session_id, tool_name,
                           session_turn_number,
                           prompt_tokens - lagInFrame(prompt_tokens, 1, 0)
                               OVER (PARTITION BY session_id ORDER BY session_turn_number) AS token_delta
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {{start_date:Date}}
                      AND tool_calls_count > 0
                      {sf}
                )
                GROUP BY session_id
                HAVING max_delta > {{delta:Int64}}
                ORDER BY max_delta DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "delta": delta_threshold},
            )
            for row in rows.result_rows:
                sid, tool, worst_turn, max_delta = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"A tool call added ~{int(max_delta):,} tokens to context at turn "
                        f"{int(worst_turn)}. Scope commands tightly — 'run tests for auth "
                        f"module' not 'run all tests'. Use hooks to truncate command output."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(max_delta / 1000) * 10,
                    "estimated_savings_label": f"~{int(max_delta):,} tokens of overhead per subsequent turn",
                    "evidence": {"session_id": sid, "turn_number": int(worst_turn),
                                 "token_delta": int(max_delta)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CM-05 detection failed: %s", exc)
        return recs


    async def _detect_cm_subagent_underuse(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CM-06: 10+ unique files, heavy exploration in first 5 turns."""
        rule = rule_map.get("DR-CM-06")
        if not rule:
            return []
        min_files = rule.threshold_config.get("min_unique_files", 10)
        min_early = rule.threshold_config.get("min_early_reads", 3)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       uniqExactArray(groupArrayArray(files_read)) AS unique_files,
                       countIf(session_turn_number <= 5 AND length(files_read) > 0) AS early_reads
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING unique_files > {{min_files:UInt32}}
                   AND early_reads >= {{min_early:UInt32}}
                ORDER BY unique_files DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_files": min_files, "min_early": min_early},
            )
            for row in rows.result_rows:
                sid, tool, uniq, early = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"Claude read {int(uniq)} files in this session — {int(early)} "
                        f"file-reading turns in the first 5. Use subagents for investigation: "
                        f"'Use subagents to investigate how auth works, then report back'."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": 180,
                    "estimated_savings_label": "Subagent exploration uses 50-70% fewer main context tokens",
                    "evidence": {"session_id": sid, "unique_files_read": int(uniq),
                                 "early_read_turns": int(early)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CM-06 detection failed: %s", exc)
        return recs


    async def _detect_cm_auto_compaction_repeated(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CM-07 (nightly): 3+ sessions with auto-compaction in 7 days."""
        rule = rule_map.get("DR-CM-07")
        if not rule:
            return []
        min_sessions = rule.threshold_config.get("min_sessions_with_compaction", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT workspace_id,
                       countIf(compaction_count > 0)  AS sessions_with_compaction,
                       sum(compaction_count)           AS total_compactions
                FROM (
                    SELECT workspace_id, session_id,
                           countIf(is_compaction = 1) AS compaction_count
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY workspace_id, session_id
                )
                GROUP BY workspace_id
                HAVING sessions_with_compaction >= {min_sessions:UInt32}
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_sessions": min_sessions},
            )
            for row in rows.result_rows:
                _, sessions_comp, total_comp = row
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Auto-compaction triggered in {int(sessions_comp)} sessions "
                        f"this week ({int(total_comp)} times total). Run /compact proactively "
                        f"at natural breakpoints — after each completed task, before 70% context."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": 120,
                    "estimated_savings_label": "Proactive compaction saves ~20% vs waiting for auto-compaction",
                    "evidence": {"sessions_with_compaction": int(sessions_comp),
                                 "total_compactions": int(total_comp)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CM-07 detection failed: %s", exc)
        return recs

    # ── File & Codebase Analysis ───────────────────────────────────────────────

