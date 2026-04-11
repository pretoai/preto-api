"""Knowledge Management rules — P2 weekly (DR-KM-01..04)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _KMRulesMixin:
    """Knowledge Management detection rules (DR-KM-01..04)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_km_knowledge_loss(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-KM-01 (weekly): Same files read in early turns of 4+ separate sessions."""
        rule = rule_map.get("DR-KM-01")
        if not rule:
            return []
        min_sessions = rule.threshold_config.get("min_sessions_reading", 4)
        early_turns = rule.threshold_config.get("early_turns", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT file_path, uniqExact(session_id) AS sessions_reading
                FROM (
                    SELECT session_id, f AS file_path
                    FROM llm_requests
                    ARRAY JOIN files_read AS f
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND turn_number <= {early_turns:UInt32}
                      AND length(files_read) > 0
                )
                GROUP BY file_path
                HAVING sessions_reading >= {min_sessions:UInt32}
                ORDER BY sessions_reading DESC
                LIMIT 5
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "early_turns": early_turns,
                    "min_sessions": min_sessions,
                },
            )
            knowledge_gaps: list[dict[str, Any]] = []
            for row in rows.result_rows:
                file_path, sessions = str(row[0]), int(row[1] or 0)
                knowledge_gaps.append({"file": file_path, "sessions": sessions})

            if not knowledge_gaps:
                return recs

            top_file = knowledge_gaps[0]["file"]
            top_sessions = knowledge_gaps[0]["sessions"]
            recs.append({
                "rule_id": rule.id, "tool_name": "",
                "title": rule.title,
                "description": (
                    f"{len(knowledge_gaps)} files are being re-read at the start of many sessions — "
                    f"'{top_file}' was re-read in {top_sessions} separate sessions. "
                    f"This is a knowledge loss signal: what Claude learned about these files "
                    f"isn't being persisted. Document key decisions and architecture in CLAUDE.md "
                    f"to avoid re-explaining them every session."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": top_sessions * 15,
                "estimated_savings_label": "Persist key architectural decisions in CLAUDE.md",
                "evidence": {
                    "files_re_read_across_sessions": len(knowledge_gaps),
                    "top_file": top_file,
                    "top_file_sessions": top_sessions,
                    "all_files": knowledge_gaps,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        except Exception as exc:
            logger.warning("KM-01 detection failed: %s", exc)
        return recs

    async def _detect_km_subdirectory_memory(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-KM-02 (weekly): Deep path reads (4+ levels) at session start — no subdirectory CLAUDE.md."""
        rule = rule_map.get("DR-KM-02")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count(DISTINCT session_id) AS sessions_with_deep_reads,
                       count(DISTINCT subdir) AS unique_subdirs
                FROM (
                    SELECT session_id,
                           f AS file_path,
                           arrayStringConcat(
                               arraySlice(splitByChar('/', f), 1, 3), '/'
                           ) AS subdir
                    FROM llm_requests
                    ARRAY JOIN files_read AS f
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND turn_number <= 2
                      AND length(splitByChar('/', f)) >= 4
                      AND length(files_read) > 0
                )
                HAVING sessions_with_deep_reads >= 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                sessions = int(row[0] or 0)
                unique_subdirs = int(row[1] or 0)
                if sessions < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{sessions} sessions started by reading deeply nested files "
                        f"across {unique_subdirs} subdirectories. Deep early reads suggest "
                        f"Claude is re-discovering subdirectory structure each session. "
                        f"Add CLAUDE.md files in key subdirectories to provide local context "
                        f"without re-reading every file."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": sessions * 10,
                    "estimated_savings_label": "Add subdirectory CLAUDE.md files for local context",
                    "evidence": {
                        "sessions_with_deep_reads": sessions,
                        "unique_subdirs": unique_subdirs,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("KM-02 detection failed: %s", exc)
        return recs

    async def _detect_km_no_decision_logging(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-KM-03 (weekly): Long sessions with no writes to doc/decision files."""
        rule = rule_map.get("DR-KM-03")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS sessions_without_docs
                FROM (
                    SELECT session_id,
                           count() AS turns,
                           sum(total_cost_cents) AS cost,
                           countIf(
                               arrayExists(
                                   f -> (f LIKE '%CLAUDE%' OR f LIKE '%.md' OR f LIKE '%decision%'
                                         OR f LIKE '%adr%' OR f LIKE '%docs/%'),
                                   files_written
                               )
                           ) AS doc_write_turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING turns >= 10 AND cost >= 50 AND doc_write_turns = 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                sessions_without_docs = int(row[0] or 0)
                if sessions_without_docs < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{sessions_without_docs} long, expensive sessions produced no documentation "
                        f"or decision records. Key decisions made with Claude are lost between sessions. "
                        f"End each significant session by asking Claude to summarize decisions into "
                        f"CLAUDE.md or an ADR — this context pays forward to every future session."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": sessions_without_docs * 12,
                    "estimated_savings_label": "Log key decisions to CLAUDE.md to reduce future re-explanation",
                    "evidence": {"long_sessions_without_docs": sessions_without_docs},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("KM-03 detection failed: %s", exc)
        return recs

    async def _detect_km_monorepo_no_sub_memory(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-KM-04 (weekly): Files accessed across 3+ distinct top-level directories — monorepo with no sub-CLAUDE.md."""
        rule = rule_map.get("DR-KM-04")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS monorepo_sessions
                FROM (
                    SELECT session_id,
                           uniqExact(
                               arrayStringConcat(arraySlice(splitByChar('/', f), 1, 2), '/')
                           ) AS top_dirs
                    FROM llm_requests
                    ARRAY JOIN files_read AS f
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND length(files_read) > 0
                    GROUP BY session_id
                    HAVING top_dirs >= 3
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                monorepo_sessions = int(row[0] or 0)
                if monorepo_sessions < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{monorepo_sessions} sessions read files across 3+ top-level directories "
                        f"— a strong monorepo signal. Without package-level CLAUDE.md files, "
                        f"Claude reloads the entire project context for each package. "
                        f"Add CLAUDE.md files in each package root describing its responsibilities "
                        f"and boundaries."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": monorepo_sessions * 15,
                    "estimated_savings_label": "Add package-level CLAUDE.md files in monorepo subdirectories",
                    "evidence": {"monorepo_cross_package_sessions": monorepo_sessions},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("KM-04 detection failed: %s", exc)
        return recs
