"""Config & Setup rules — P1 nightly (DR-CS-01..04)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _CSRulesMixin:
    """Config & Setup detection rules (DR-CS-01..04)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    # ------------------------------------------------------------------
    # DR-CS-01 — Rule 30: CLAUDE.md Oversized
    # ------------------------------------------------------------------

    async def _detect_cs_claude_md_oversized(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CS-01 (nightly): Average session startup > 6K tokens — large CLAUDE.md."""
        rule = rule_map.get("DR-CS-01")
        if not rule:
            return []
        max_startup = rule.threshold_config.get("max_startup_tokens", 6000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT avg(startup_tokens) AS avg_startup, count() AS sessions
                FROM (
                    SELECT session_id, anyIf(prompt_tokens, turn_number = 1) AS startup_tokens
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING startup_tokens > 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                avg_startup, sessions = int(row[0] or 0), int(row[1] or 0)
                if sessions < 3 or avg_startup < max_startup:
                    continue
                excess_tokens = avg_startup - 3000  # Preto average ~3K
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your CLAUDE.md costs ~{avg_startup // 1000}K tokens per session "
                        f"(recommended: under 5K, Preto average: ~3K). "
                        f"Every token in CLAUDE.md is loaded on every session start and "
                        f"consumed on every turn. "
                        f"Cut descriptive/aspirational content — keep only behavior-changing rules."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(excess_tokens * 0.00015 * sessions * 4),
                    "estimated_savings_label": f"Trimming CLAUDE.md from {avg_startup // 1000}K to 3K saves tokens every session",
                    "evidence": {"avg_startup_tokens": avg_startup, "sessions_analyzed": sessions},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CS-01 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-CS-02 — Rule 31: Missing .claudeignore
    # ------------------------------------------------------------------

    async def _detect_cs_missing_claudeignore(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CS-02 (nightly): Files from node_modules, dist, build, etc. being read."""
        rule = rule_map.get("DR-CS-02")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count(DISTINCT f) AS ignored_file_reads
                FROM llm_requests
                ARRAY JOIN files_read AS f
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND length(files_read) > 0
                  AND (
                      f LIKE '%node_modules%'
                   OR f LIKE '%/dist/%'
                   OR f LIKE '%/.git/%'
                   OR f LIKE '%/build/%'
                   OR f LIKE '%/vendor/%'
                   OR f LIKE '%/__pycache__%'
                   OR f LIKE '%.pyc'
                  )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                ignored_reads = int(row[0] or 0)
                if ignored_reads < 1:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Claude read {ignored_reads} files from directories that should be ignored "
                        f"(node_modules, dist, build, .git, vendor, __pycache__). "
                        f"Add a .claudeignore file to prevent accidental context pollution "
                        f"and reduce file scanning costs."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": ignored_reads * 2,
                    "estimated_savings_label": "Add .claudeignore to prevent scanning build artifacts",
                    "evidence": {"files_from_ignored_dirs": ignored_reads},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CS-02 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-CS-03 — Rule 32: Stale Plugins / Extensions
    # ------------------------------------------------------------------

    async def _detect_cs_stale_plugins(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CS-03 (nightly): Consistently very high startup overhead (>12K) — stale plugins."""
        rule = rule_map.get("DR-CS-03")
        if not rule:
            return []
        min_startup = rule.threshold_config.get("min_startup_tokens", 12000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT avg(startup_tokens) AS avg_startup,
                       count() AS sessions
                FROM (
                    SELECT session_id, anyIf(prompt_tokens, turn_number = 1) AS startup_tokens
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING startup_tokens > {min_startup:UInt32}
                )
                HAVING sessions >= 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_startup": min_startup},
            )
            for row in rows.result_rows:
                avg_startup, sessions = int(row[0] or 0), int(row[1] or 0)
                if avg_startup < min_startup:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your session startup overhead is ~{avg_startup // 1000}K tokens — "
                        f"significantly above the 3-5K average. "
                        f"This usually means accumulated plugins, custom agents, and slash commands "
                        f"that load on every session. "
                        f"Run an audit: ls ~/.claude/commands/ and /doctor to remove unused plugins."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int((avg_startup - 5000) * 0.00015 * sessions * 4),
                    "estimated_savings_label": "Remove stale plugins to reduce per-session startup overhead",
                    "evidence": {"avg_startup_tokens": avg_startup, "sessions_with_high_startup": sessions},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CS-03 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-CS-04 — Rule 49: No .claudeignore in Large Repo
    # ------------------------------------------------------------------

    async def _detect_cs_no_claudeignore_large_repo(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CS-04 (nightly): Many distinct files being read + ignored-dir reads — large repo without .claudeignore."""
        rule = rule_map.get("DR-CS-04")
        if not rule:
            return []
        min_unique_files = rule.threshold_config.get("min_unique_files", 50)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    uniqExact(f) AS unique_files_read,
                    countIf(
                        f LIKE '%node_modules%' OR f LIKE '%/dist/%' OR
                        f LIKE '%/.git/%' OR f LIKE '%/build/%' OR
                        f LIKE '%/vendor/%' OR f LIKE '%/__pycache__%'
                    ) AS ignored_reads
                FROM llm_requests
                ARRAY JOIN files_read AS f
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND length(files_read) > 0
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                unique_files, ignored_reads = int(row[0] or 0), int(row[1] or 0)
                # Only fire when large repo AND ignored-dir reads present
                if unique_files < min_unique_files or ignored_reads < 1:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your project has {unique_files}+ unique files being read, "
                        f"with {ignored_reads} reads from directories that should be ignored. "
                        f"Without .claudeignore, Claude scans irrelevant files during exploration. "
                        f"Add a .claudeignore with: node_modules/, dist/, build/, .git/, vendor/"
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": ignored_reads * 2,
                    "estimated_savings_label": "Add .claudeignore to prevent large repo scanning waste",
                    "evidence": {
                        "unique_files_read": unique_files,
                        "reads_from_ignored_dirs": ignored_reads,
                        "min_unique_files_threshold": min_unique_files,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CS-04 detection failed: %s", exc)
        return recs
