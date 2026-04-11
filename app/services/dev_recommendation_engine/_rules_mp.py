"""Multi-Project & Cross-Repo rules — P1 nightly (DR-MP-01..06)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _MPRulesMixin:
    """Multi-Project & Cross-Repo detection rules (DR-MP-01..06)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_mp_context_bleed(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MP-01 (nightly): Sessions touching multiple project hashes."""
        rule = rule_map.get("DR-MP-01")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS bleed_sessions
                FROM (
                    SELECT session_id, uniqExact(project_hash) AS projects
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND project_hash != ''
                    GROUP BY session_id
                    HAVING projects > 1
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                bleed_sessions = int(row[0] or 0)
                if bleed_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{bleed_sessions} sessions this week touched multiple different projects. "
                        f"Context from one project bleeds into another, confusing Claude and "
                        f"wasting tokens on irrelevant context. Start a fresh session per project."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": bleed_sessions * 10,
                    "estimated_savings_label": "Use separate sessions per project to eliminate context bleed",
                    "evidence": {"sessions_with_context_bleed": bleed_sessions},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MP-01 detection failed: %s", exc)
        return recs

    async def _detect_mp_reexplaining_architecture(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MP-02 (nightly): Sessions where first 3+ turns have high input but no file writes."""
        rule = rule_map.get("DR-MP-02")
        if not rule:
            return []
        min_sessions = rule.threshold_config.get("min_sessions", 4)
        min_orient_tokens = rule.threshold_config.get("min_orientation_tokens", 5000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS reorient_sessions,
                       avg(early_input) AS avg_orient_tokens
                FROM (
                    SELECT session_id,
                           sumIf(prompt_tokens, turn_number <= 3) AS early_input,
                           sumIf(arrayLength(files_written), turn_number <= 3) AS early_writes
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING early_input > {min_orient:UInt32} AND early_writes = 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_orient": min_orient_tokens},
            )
            for row in rows.result_rows:
                reorient_sessions, avg_orient = int(row[0] or 0), int(row[1] or 0)
                if reorient_sessions < min_sessions:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{reorient_sessions} sessions started with {avg_orient // 1000}K+ tokens "
                        f"of architecture explanation in the first 3 turns but no file writes. "
                        f"Add these patterns to CLAUDE.md so Claude knows your project context "
                        f"from session start — no re-explanation needed."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(avg_orient * 0.00015 * reorient_sessions),
                    "estimated_savings_label": "Add repeated explanations to CLAUDE.md to eliminate re-orientation",
                    "evidence": {
                        "reorientation_sessions": reorient_sessions,
                        "avg_orientation_tokens": avg_orient,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MP-02 detection failed: %s", exc)
        return recs

    async def _detect_mp_no_cross_repo_claude_md(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MP-03 (nightly): Multiple projects with repeated high-input early turns — no cross-repo context."""
        rule = rule_map.get("DR-MP-03")
        if not rule:
            return []
        min_projects = rule.threshold_config.get("min_projects", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT uniqExact(project_hash) AS multi_projects
                FROM (
                    SELECT project_hash,
                           avg(early_input) AS avg_early
                    FROM (
                        SELECT session_id, anyLast(project_hash) AS project_hash,
                               sumIf(prompt_tokens, turn_number <= 2) AS early_input
                        FROM llm_requests
                        WHERE workspace_id = {workspace_id:UInt32}
                          AND source = 'daemon'
                          AND toDate(timestamp) >= {start_date:Date}
                          AND project_hash != ''
                        GROUP BY session_id
                    )
                    GROUP BY project_hash
                    HAVING avg_early > 5000
                )
                HAVING multi_projects >= {min_projects:UInt32}
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_projects": min_projects},
            )
            for row in rows.result_rows:
                multi_projects = int(row[0] or 0)
                if multi_projects < min_projects:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{multi_projects} projects show repeated high-cost session starts "
                        f"without cross-project context. Add cross-references in each repo's "
                        f"CLAUDE.md to shared types and contracts so Claude knows the full picture "
                        f"without re-explanation in each project."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": multi_projects * 15,
                    "estimated_savings_label": "Cross-repo CLAUDE.md references eliminate repeated context explanations",
                    "evidence": {"projects_with_reorientation": multi_projects},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MP-03 detection failed: %s", exc)
        return recs

    async def _detect_mp_redundant_reads_same_day(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MP-04 (nightly): Same files read in 3+ separate sessions on the same day."""
        rule = rule_map.get("DR-MP-04")
        if not rule:
            return []
        min_sessions = rule.threshold_config.get("min_sessions_reading", 3)
        min_reads = rule.threshold_config.get("min_total_reads", 5)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count(DISTINCT f) AS repeated_files,
                       max(session_count) AS max_sessions_per_file
                FROM (
                    SELECT f, toDate(timestamp) AS day,
                           uniqExact(session_id) AS session_count,
                           count() AS total_reads
                    FROM llm_requests
                    ARRAY JOIN files_read AS f
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND length(files_read) > 0
                    GROUP BY f, day
                    HAVING session_count >= {min_sessions:UInt32}
                       AND total_reads >= {min_reads:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_sessions": min_sessions, "min_reads": min_reads},
            )
            for row in rows.result_rows:
                repeated_files, max_sessions = int(row[0] or 0), int(row[1] or 0)
                if repeated_files < 1:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{repeated_files} files were read in {max_sessions}+ separate sessions "
                        f"on the same day. When you start a new session on the same project, "
                        f"Claude re-reads the same core files. Save key summaries to CLAUDE.md "
                        f"after your first session: \"Summarize key patterns from [file] and add to CLAUDE.md\"."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": repeated_files * max_sessions * 5,
                    "estimated_savings_label": "CLAUDE.md summaries eliminate per-session re-reads",
                    "evidence": {
                        "files_repeatedly_read": repeated_files,
                        "max_sessions_reading_same_file": max_sessions,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MP-04 detection failed: %s", exc)
        return recs

    async def _detect_mp_no_progress_handoff(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MP-05 (nightly): Multiple same-project restarts within 4h without notes."""
        rule = rule_map.get("DR-MP-05")
        if not rule:
            return []
        min_restarts = rule.threshold_config.get("min_restart_count", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                WITH sessions AS (
                    SELECT session_id,
                           anyLast(project_hash) AS project_hash,
                           min(timestamp) AS started_at,
                           max(timestamp) AS ended_at,
                           count() AS total_turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND project_hash != ''
                    GROUP BY session_id
                )
                SELECT count() AS restart_pairs
                FROM sessions s1
                JOIN sessions s2
                    ON s1.project_hash = s2.project_hash
                   AND s2.started_at > s1.ended_at
                   AND s2.started_at < s1.ended_at + INTERVAL 4 HOUR
                WHERE s1.total_turns > 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                restart_count = int(row[0] or 0)
                if restart_count < min_restarts:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"You restarted sessions {restart_count} times on the same project "
                        f"within 4 hours — each restart means Claude re-orients from scratch. "
                        f"Before ending a long session: "
                        f"/compact Focus on what we've done and what's next, "
                        f"or: \"Write a brief progress.md with current state\". "
                        f"Start the next session with: \"Read progress.md and continue\"."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": restart_count * 20,
                    "estimated_savings_label": "Progress handoff notes eliminate per-restart re-orientation",
                    "evidence": {"same_project_restarts": restart_count},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MP-05 detection failed: %s", exc)
        return recs

    async def _detect_mp_global_claude_md_overused(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MP-06 (nightly): Consistently high startup even for small/simple projects."""
        rule = rule_map.get("DR-MP-06")
        if not rule:
            return []
        min_startup = rule.threshold_config.get("min_startup_tokens", 6000)
        min_projects = rule.threshold_config.get("min_projects", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT uniqExact(project_hash) AS project_count,
                       avg(startup_tokens) AS avg_startup
                FROM (
                    SELECT anyLast(project_hash) AS project_hash,
                           anyIf(prompt_tokens, turn_number = 1) AS startup_tokens
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND project_hash != ''
                    GROUP BY session_id
                    HAVING startup_tokens > {min_startup:UInt32}
                )
                HAVING project_count >= {min_projects:UInt32}
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_startup": min_startup, "min_projects": min_projects},
            )
            for row in rows.result_rows:
                project_count, avg_startup = int(row[0] or 0), int(row[1] or 0)
                if project_count < min_projects:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your global CLAUDE.md loads ~{avg_startup // 1000}K tokens "
                        f"across {project_count} different projects — including small ones "
                        f"that don't need most of those rules. "
                        f"Move project-specific rules to each project's own CLAUDE.md. "
                        f"The global file should contain only truly universal rules."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int((avg_startup - 3000) * 0.00015 * project_count * 4),
                    "estimated_savings_label": "Move project rules to local CLAUDE.md to reduce global overhead",
                    "evidence": {
                        "projects_with_high_startup": project_count,
                        "avg_startup_tokens": avg_startup,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MP-06 detection failed: %s", exc)
        return recs
