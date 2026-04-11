"""Prompt Quality rules — P1 nightly, opt-in (DR-PQ-01..05).

All methods gate on workspace.log_prompts == True AND queries the llm_prompts table.
These rules are tier_required='pro' in the seed migration.
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _PQRulesMixin:
    """Prompt Quality detection rules (DR-PQ-01..05) — opt-in, requires log_prompts."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _prompt_logging_enabled(self, workspace_id: int) -> bool:
        """Return True if this workspace has prompt logging enabled."""
        try:
            from app.models.workspace import Workspace
            ws = await self.db.get(Workspace, workspace_id)
            return bool(getattr(ws, "log_prompts", False))
        except Exception:
            return False

    async def _detect_pq_vague_prompts(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PQ-01 (nightly, opt-in): Prompts under 20 words leading to 3+ follow-up turns."""
        rule = rule_map.get("DR-PQ-01")
        if not rule:
            return []
        if not await self._prompt_logging_enabled(workspace_id):
            return []
        # Prompt-level analysis requires llm_prompts table (prompt text stored separately)
        # This is a simplified proxy: short first turns followed by many additional turns
        from app.core.clickhouse import execute_query
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS vague_sessions
                FROM (
                    SELECT session_id,
                           anyIf(prompt_tokens, turn_number = 1) AS first_turn_tokens,
                           count() AS total_turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING first_turn_tokens < 200 AND total_turns >= 5
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                vague_count = int(row[0] or 0)
                if vague_count < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{vague_count} sessions started with very short first prompts (<200 tokens) "
                        f"and required 5+ turns to complete. Specific, detailed prompts get it right "
                        f"on the first try — saving clarification loops."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": vague_count * 8,
                    "estimated_savings_label": "Specific prompts reduce clarification loop costs",
                    "evidence": {"sessions_with_vague_prompts": vague_count},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("PQ-01 detection failed: %s", exc)
        return recs

    async def _detect_pq_repeated_intent(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PQ-02 (nightly, opt-in): Similar prompt sent multiple times in same session."""
        rule = rule_map.get("DR-PQ-02")
        if not rule:
            return []
        if not await self._prompt_logging_enabled(workspace_id):
            return []
        # Proxy: sessions with many turns where per-turn input stays high (user re-explaining)
        from app.core.clickhouse import execute_query
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS repeat_sessions
                FROM (
                    SELECT session_id,
                           count() AS turns,
                           countIf(prompt_tokens > 500) AS heavy_input_turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING turns >= 6 AND heavy_input_turns >= turns * 0.6
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                repeat_sessions = int(row[0] or 0)
                if repeat_sessions < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{repeat_sessions} sessions had consistently heavy user input across "
                        f"most turns — a sign of repeated re-explaining. Be specific upfront: "
                        f"the first attempt with full context typically gets the best result."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": repeat_sessions * 10,
                    "estimated_savings_label": "Specific first prompts reduce re-explanation overhead",
                    "evidence": {"sessions_with_repeated_intent": repeat_sessions},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("PQ-02 detection failed: %s", exc)
        return recs

    async def _detect_pq_context_already_available(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PQ-03 (nightly, opt-in): User sends context Claude already has from CLAUDE.md."""
        rule = rule_map.get("DR-PQ-03")
        if not rule:
            return []
        if not await self._prompt_logging_enabled(workspace_id):
            return []
        # Detection requires prompt text — not yet available without llm_prompts join
        # Return empty until prompt text analysis is implemented
        logger.debug("PQ-03 requires prompt text analysis — not yet implemented")
        return []

    async def _detect_pq_task_scope_too_large(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PQ-04 (nightly, opt-in): Single prompt requesting changes across 4+ files."""
        rule = rule_map.get("DR-PQ-04")
        if not rule:
            return []
        if not await self._prompt_logging_enabled(workspace_id):
            return []
        from app.core.clickhouse import execute_query
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS broad_prompts
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND turn_number = 1
                  AND arrayLength(files_written) >= 4
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                broad_prompts = int(row[0] or 0)
                if broad_prompts < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{broad_prompts} first turns resulted in writes to 4+ files immediately. "
                        f"Single prompts requesting changes across many files keep context bloated "
                        f"and make it harder to review Claude's work. "
                        f"Break large tasks into focused per-file prompts."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": broad_prompts * 10,
                    "estimated_savings_label": "Smaller-scope prompts reduce context bloat and improve quality",
                    "evidence": {"broad_scope_prompts": broad_prompts},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("PQ-04 detection failed: %s", exc)
        return recs

    async def _detect_pq_missing_file_refs(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PQ-05 (nightly, opt-in): Long prompts describing code structure instead of @file references."""
        rule = rule_map.get("DR-PQ-05")
        if not rule:
            return []
        if not await self._prompt_logging_enabled(workspace_id):
            return []
        from app.core.clickhouse import execute_query
        recs: list[dict[str, Any]] = []
        try:
            # Proxy: very high first-turn input with very few files read at turn 1
            rows = execute_query(
                """
                SELECT count() AS verbose_prompts
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND turn_number = 1
                  AND prompt_tokens > 1500
                  AND arrayLength(files_read) = 0
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                verbose_prompts = int(row[0] or 0)
                if verbose_prompts < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{verbose_prompts} first turns had long prompts (1500+ tokens) "
                        f"with no file reads — likely describing code structure in text. "
                        f"Use @filename references instead: Claude gets the same context "
                        f"from the actual file in fewer tokens."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": verbose_prompts * 5,
                    "estimated_savings_label": "Use @file references instead of text descriptions",
                    "evidence": {"verbose_description_prompts": verbose_prompts},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("PQ-05 detection failed: %s", exc)
        return recs
