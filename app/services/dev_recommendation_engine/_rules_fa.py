"""File analysis detection methods for DevRecommendationEngine."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any, TYPE_CHECKING

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)



class _FARulesMixin:
    """File and codebase analysis detection rules (DR-FA-01 to DR-FA-06)."""

    db: AsyncSession  # set by DevRecommendationEngine.__init__
    _active_session_ids: list[str]  # set by DevRecommendationEngine.__init__

    # Provided by _HelpersMixin — declared here for type checker awareness
    def _session_id_filter(self) -> str: ...  # type: ignore[empty-body]
    def _make_rec(self, rule: DevRecommendationRule, *, start_date: date, end_date: date, **kwargs: Any) -> dict[str, Any]: ...  # type: ignore[empty-body]

    async def _detect_fa_redundant_reads(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-FA-01: Same file read 3+ times in one session."""
        rule = rule_map.get("DR-FA-01")
        if not rule:
            return []
        min_reads = rule.threshold_config.get("min_read_count", 3)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       file_path,
                       count() AS read_count
                FROM (
                    SELECT session_id, tool_name,
                           arrayJoin(files_read) AS file_path
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {{start_date:Date}}
                      AND length(files_read) > 0
                      {sf}
                )
                GROUP BY session_id, file_path
                HAVING read_count >= {{min_reads:UInt32}}
                ORDER BY read_count DESC
                LIMIT 20
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_reads": min_reads},
            )
            # Group by session, pick worst file
            seen: dict[str, dict] = {}
            for row in rows.result_rows:
                sid, tool, file_path, read_count = row
                if sid not in seen or int(read_count) > seen[sid]["evidence"]["read_count"]:
                    wasted = int(read_count) - 1
                    seen[sid] = {
                        "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                        "title": rule.title,
                        "description": (
                            f"'{file_path}' was read {int(read_count)} times in this session. "
                            f"Once Claude has read a file, re-reading adds full content to context "
                            f"again. Reference files by name instead of re-reading them."
                        ),
                        "severity": "high" if int(read_count) >= 5 else "medium",
                        "estimated_savings_cents_monthly": wasted * 20,
                        "estimated_savings_label": f"{wasted} redundant reads wasted in this session",
                        "evidence": {"session_id": sid, "file_path": file_path,
                                     "read_count": int(read_count)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    }
            recs.extend(seen.values())
        except Exception as exc:
            logger.warning("FA-01 detection failed: %s", exc)
        return recs


    async def _detect_fa_full_file_small_change(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-FA-02: Input > 10x output AND output < 2000 tokens — lots of reading, tiny change."""
        rule = rule_map.get("DR-FA-02")
        if not rule:
            return []
        ratio = rule.threshold_config.get("input_output_ratio", 10)
        max_out = rule.threshold_config.get("max_output_tokens", 2000)
        min_files = rule.threshold_config.get("min_files", 3)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       sum(prompt_tokens) AS total_input,
                       sum(completion_tokens) AS total_output,
                       uniqExactArray(groupArrayArray(files_read)) AS files_read_count
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING total_output > 0
                   AND total_input > {{ratio:UInt32}} * total_output
                   AND total_output < {{max_out:UInt32}}
                   AND files_read_count > {{min_files:UInt32}}
                ORDER BY total_input DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "ratio": ratio, "max_out": max_out, "min_files": min_files},
            )
            for row in rows.result_rows:
                sid, tool, total_in, total_out, files = row
                actual_ratio = int(total_in) // max(int(total_out), 1)
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"Session read {int(total_in):,} input tokens but only produced "
                        f"{int(total_out):,} output across {int(files)} files ({actual_ratio}x ratio). "
                        f"Use line references like '@auth.ts:67-72' instead of loading full files."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(total_in) // 500,
                    "estimated_savings_label": "Targeted line references reduce input tokens by 60-80%",
                    "evidence": {"session_id": sid, "total_input_tokens": int(total_in),
                                 "total_output_tokens": int(total_out),
                                 "input_output_ratio": actual_ratio, "files_read": int(files)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("FA-02 detection failed: %s", exc)
        return recs


    async def _detect_fa_codebase_scan(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-FA-03: 10+ files read but ≤ 3 files modified."""
        rule = rule_map.get("DR-FA-03")
        if not rule:
            return []
        min_reads = rule.threshold_config.get("min_files_read", 10)
        max_writes = rule.threshold_config.get("max_files_modified", 3)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       uniqExactArray(groupArrayArray(files_read))    AS read_count,
                       uniqExactArray(groupArrayArray(files_written))  AS write_count
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING read_count > {{min_reads:UInt32}}
                   AND write_count <= {{max_writes:UInt32}}
                ORDER BY read_count DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_reads": min_reads, "max_writes": max_writes},
            )
            for row in rows.result_rows:
                sid, tool, reads, writes = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"Claude read {int(reads)} files but only modified {int(writes)} "
                        f"in this session. Scope with explicit file references: "
                        f"'In auth.ts and user.ts only, fix the JWT validation'."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(reads) * 8,
                    "estimated_savings_label": "Targeted sessions use 3-5x fewer tokens than unscoped scans",
                    "evidence": {"session_id": sid, "files_read": int(reads),
                                 "files_modified": int(writes)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("FA-03 detection failed: %s", exc)
        return recs


    async def _detect_fa_unscoped_investigation(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-FA-04: 15+ file read events total, 4+ file-reading turns in first 5 turns."""
        rule = rule_map.get("DR-FA-04")
        if not rule:
            return []
        min_events = rule.threshold_config.get("min_file_events", 15)
        min_early = rule.threshold_config.get("min_early_read_turns", 4)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       sum(length(files_read)) AS total_file_events,
                       countIf(session_turn_number <= 5 AND length(files_read) > 0) AS early_turns
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING total_file_events > {{min_events:UInt32}}
                   AND early_turns >= {{min_early:UInt32}}
                ORDER BY total_file_events DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_events": min_events, "min_early": min_early},
            )
            for row in rows.result_rows:
                sid, tool, events, early = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"Claude read {int(events)} files — {int(early)} file-reading turns "
                        f"in the first 5. Unscoped investigation fills context before any work "
                        f"begins. Scope narrowly: 'Read src/auth/jwt.ts and explain token refresh'."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": int(events) * 12,
                    "estimated_savings_label": "Unscoped investigations consume 50-70% of context before work starts",
                    "evidence": {"session_id": sid, "total_file_read_events": int(events),
                                 "early_read_turns": int(early)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("FA-04 detection failed: %s", exc)
        return recs


    async def _detect_fa_large_log_output(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-FA-05: Single turn adds 10K+ tokens (large command output or file)."""
        rule = rule_map.get("DR-FA-05")
        if not rule:
            return []
        jump_threshold = rule.threshold_config.get("token_jump_threshold", 10000)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       argMax(session_turn_number, token_jump) AS worst_turn,
                       max(token_jump) AS max_jump
                FROM (
                    SELECT session_id, tool_name, session_turn_number,
                           prompt_tokens - lagInFrame(prompt_tokens, 1, 0)
                               OVER (PARTITION BY session_id ORDER BY session_turn_number) AS token_jump
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {{start_date:Date}}
                      {sf}
                )
                GROUP BY session_id
                HAVING max_jump > {{threshold:Int64}}
                ORDER BY max_jump DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "threshold": jump_threshold},
            )
            for row in rows.result_rows:
                sid, tool, worst_turn, max_jump = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"A command or file added ~{int(max_jump):,} tokens at turn "
                        f"{int(worst_turn)}. Common causes: full test suites, codebase-wide "
                        f"grep, large files. Use hooks to truncate output; read specific line ranges."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": int(max_jump) // 100,
                    "estimated_savings_label": f"~{int(max_jump):,} tokens of overhead in every subsequent turn",
                    "evidence": {"session_id": sid, "turn_number": int(worst_turn),
                                 "token_jump": int(max_jump)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("FA-05 detection failed: %s", exc)
        return recs


    async def _detect_fa_doc_context_filler(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-FA-06 (nightly): First-turn input > 8K AND > 3x average turn."""
        rule = rule_map.get("DR-FA-06")
        if not rule:
            return []
        min_startup = rule.threshold_config.get("min_first_turn_tokens", 8000)
        startup_ratio = rule.threshold_config.get("startup_ratio", 3.0)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT workspace_id,
                       avg(first_turn_input)                             AS avg_startup,
                       count(DISTINCT session_id)                        AS session_count
                FROM (
                    SELECT workspace_id, session_id,
                           minIf(prompt_tokens, session_turn_number <= 1) AS first_turn_input,
                           avg(prompt_tokens)                             AS avg_turn_input
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY workspace_id, session_id
                    HAVING first_turn_input > {min_startup:UInt32}
                       AND first_turn_input > {startup_ratio:Float32} * avg_turn_input
                )
                GROUP BY workspace_id
                HAVING session_count >= 3
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_startup": min_startup, "startup_ratio": startup_ratio},
            )
            for row in rows.result_rows:
                _, avg_startup, session_count = row
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Sessions start with ~{int(avg_startup):,} tokens of overhead before "
                        f"you type anything (across {int(session_count)} sessions). "
                        f"Keep CLAUDE.md under 5K tokens and disable unused MCP servers with /mcp."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(avg_startup) // 200 * int(session_count),
                    "estimated_savings_label": "Reducing startup overhead saves tokens on every session",
                    "evidence": {"avg_startup_tokens": int(avg_startup),
                                 "sessions_affected": int(session_count)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("FA-06 detection failed: %s", exc)
        return recs

    # ── Peak Hours & Timing ────────────────────────────────────────────────────

