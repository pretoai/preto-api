"""Model Selection rules — P1 nightly (DR-MS-01..03)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _MSRulesMixin:
    """Model Selection detection rules (DR-MS-01..03)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    # ------------------------------------------------------------------
    # DR-MS-01 — Rule 3: Wrong Model for Task Complexity
    # ------------------------------------------------------------------

    async def _detect_ms_wrong_model_complexity(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MS-01 (nightly): 5+ Opus turns with < 100 output tokens — simple tasks on expensive model."""
        rule = rule_map.get("DR-MS-01")
        if not rule:
            return []
        min_turns = rule.threshold_config.get("min_opus_simple_turns", 5)
        max_output = rule.threshold_config.get("max_output_tokens", 100)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    count() AS simple_turns,
                    sum(completion_tokens) AS total_output,
                    groupArray(5)(session_id) AS example_sessions
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND lower(model) LIKE '%opus%'
                  AND completion_tokens < {max_output:UInt32}
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "max_output": max_output},
            )
            for row in rows.result_rows:
                simple_turns, _total_output, _examples = row
                if int(simple_turns) >= min_turns:
                    savings_pct = 80  # Haiku ~5x cheaper than Opus
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"{int(simple_turns)} Opus turns this week produced under "
                            f"{max_output} output tokens each. Opus costs 5x more than Haiku "
                            f"per token — for simple lookups and formatting, Haiku gives "
                            f"identical results. Switch with /model during a session."
                        ),
                        "severity": "medium",
                        "estimated_savings_cents_monthly": int(simple_turns) * 15,
                        "estimated_savings_label": f"Switching simple tasks to Haiku saves ~{savings_pct}% on those turns",
                        "evidence": {"simple_opus_turns": int(simple_turns), "max_output_threshold": max_output},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("MS-01 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-MS-02 — Rule 53: Cursor Auto Mode Not Used
    # ------------------------------------------------------------------

    async def _detect_ms_cursor_auto_mode_not_used(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MS-02 (nightly): 80%+ of Cursor requests use manually selected models."""
        rule = rule_map.get("DR-MS-02")
        if not rule:
            return []
        manual_pct_threshold = rule.threshold_config.get("manual_pct_threshold", 80)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    count() AS total_requests,
                    countIf(lower(model) NOT LIKE '%auto%') AS manual_requests
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'proxy'
                  AND tool_name = 'cursor'
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                total, manual = int(row[0]), int(row[1])
                if total < 20:
                    continue
                manual_pct = int(manual / total * 100) if total > 0 else 0
                if manual_pct >= manual_pct_threshold:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "cursor",
                        "title": rule.title,
                        "description": (
                            f"{manual_pct}% of your Cursor requests ({manual}/{total}) use "
                            f"manually selected models. Cursor's Auto mode applies a 10% "
                            f"discount on all premium requests and routes each task to the "
                            f"cheapest effective model. Enable Auto in Cursor Settings."
                        ),
                        "severity": "low",
                        "estimated_savings_cents_monthly": int(total * 0.1 * 2),
                        "estimated_savings_label": "Auto mode 10% discount + smart routing savings",
                        "evidence": {"total_requests": total, "manual_requests": manual, "manual_pct": manual_pct},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("MS-02 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-MS-03 — Rule 80: Free Tier Underutilized
    # ------------------------------------------------------------------

    async def _detect_ms_free_tier_underutilized(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MS-03 (nightly): 10+ sessions ≤3 turns, <500 output tokens — ideal for free tools."""
        rule = rule_map.get("DR-MS-03")
        if not rule:
            return []
        min_simple_sessions = rule.threshold_config.get("min_simple_sessions", 10)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS simple_sessions
                FROM (
                    SELECT session_id,
                           count() AS turns,
                           sum(completion_tokens) AS total_output,
                           sum(total_tokens) AS total_tokens
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING turns <= 3 AND total_output < 500 AND total_tokens < 5000
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                simple_sessions = int(row[0])
                if simple_sessions >= min_simple_sessions:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"{simple_sessions} sessions this week were very light "
                            f"(≤3 turns, <500 output tokens). Gemini CLI offers 1,000 "
                            f"free requests/day with a 1M token context window — ideal for "
                            f"quick lookups and code exploration that don't need Claude's reasoning."
                        ),
                        "severity": "low",
                        "estimated_savings_cents_monthly": simple_sessions * 5,
                        "estimated_savings_label": "Move lightweight sessions to free tools",
                        "evidence": {"simple_sessions": simple_sessions},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("MS-03 detection failed: %s", exc)
        return recs
