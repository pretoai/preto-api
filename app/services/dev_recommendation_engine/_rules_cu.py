"""Cursor-Specific rules — P1 nightly (DR-CU-01..06)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_CURSOR_FILTER = "AND source = 'proxy' AND tool_name = 'cursor'"


class _CURulesMixin:
    """Cursor-specific detection rules (DR-CU-01..06)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_cu_codebase_overuse(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CU-01 (nightly): Cursor @Codebase with very high input but low output — over-fetching."""
        rule = rule_map.get("DR-CU-01")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT count() AS overuse_count, sum(prompt_tokens) AS wasted_tokens
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  {_CURSOR_FILTER}
                  AND toDate(timestamp) >= {{start_date:Date}}
                  AND prompt_tokens > 15000
                  AND completion_tokens < 500
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                overuse_count, wasted_tokens = int(row[0] or 0), int(row[1] or 0)
                if overuse_count < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "cursor",
                    "title": rule.title,
                    "description": (
                        f"You used @Codebase {overuse_count} times for simple questions "
                        f"(15K+ input, <500 output tokens each). "
                        f"@Codebase sends your entire indexed codebase as context. "
                        f"Use @filename for targeted context — 90% cheaper for specific questions."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(wasted_tokens * 0.00015 * 0.9 * 4),
                    "estimated_savings_label": "Replace @Codebase with @filename for targeted context",
                    "evidence": {"overuse_count": overuse_count, "wasted_tokens": wasted_tokens},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CU-01 detection failed: %s", exc)
        return recs

    async def _detect_cu_composer_vs_chat_misuse(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CU-02 (nightly): Cursor Composer sessions averaging far more tokens than Chat."""
        rule = rule_map.get("DR-CU-02")
        if not rule:
            return []
        cost_ratio_threshold = rule.threshold_config.get("composer_vs_chat_ratio", 5)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT
                    avgIf(total_cost_cents, session_id LIKE '%composer%') AS composer_avg_cost,
                    avgIf(total_cost_cents, session_id NOT LIKE '%composer%') AS chat_avg_cost,
                    countIf(session_id LIKE '%composer%') AS composer_sessions
                FROM (
                    SELECT session_id, sum(total_cost_cents) AS total_cost_cents
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      {_CURSOR_FILTER}
                      AND toDate(timestamp) >= {{start_date:Date}}
                    GROUP BY session_id
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                composer_avg, chat_avg, composer_sessions = (
                    float(row[0] or 0), float(row[1] or 0), int(row[2] or 0)
                )
                if composer_sessions < 3 or chat_avg < 1:
                    continue
                ratio = composer_avg / chat_avg if chat_avg > 0 else 0
                if ratio < cost_ratio_threshold:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "cursor",
                    "title": rule.title,
                    "description": (
                        f"Composer sessions average {int(composer_avg)} cents vs "
                        f"{int(chat_avg)} cents for Chat — {ratio:.0f}x more expensive. "
                        f"Composer carries full multi-file edit overhead. "
                        f"Reserve Composer for multi-file edits; use Chat for questions and single-file work."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int((composer_avg - chat_avg) * composer_sessions * 4),
                    "estimated_savings_label": "Use Chat mode for single-file tasks to avoid Composer overhead",
                    "evidence": {
                        "composer_avg_cents": int(composer_avg),
                        "chat_avg_cents": int(chat_avg),
                        "composer_sessions": composer_sessions,
                        "cost_ratio": round(ratio, 1),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CU-02 detection failed: %s", exc)
        return recs

    async def _detect_cu_background_agent_running(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CU-03 (nightly): Cursor sessions with long duration and minimal human interaction."""
        rule = rule_map.get("DR-CU-03")
        if not rule:
            return []
        min_duration_min = rule.threshold_config.get("min_duration_minutes", 30)
        min_tokens = rule.threshold_config.get("min_tokens", 10000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT count() AS long_sessions, avg(dur_min) AS avg_duration
                FROM (
                    SELECT session_id,
                           dateDiff('minute', min(timestamp), max(timestamp)) AS dur_min,
                           sum(total_tokens) AS tokens
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      {_CURSOR_FILTER}
                      AND toDate(timestamp) >= {{start_date:Date}}
                    GROUP BY session_id
                    HAVING dur_min > {{min_dur:UInt32}} AND tokens > {{min_tokens:UInt32}}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_dur": min_duration_min, "min_tokens": min_tokens},
            )
            for row in rows.result_rows:
                long_sessions, avg_dur = int(row[0] or 0), int(row[1] or 0)
                if long_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "cursor",
                    "title": rule.title,
                    "description": (
                        f"{long_sessions} Cursor sessions ran for {avg_dur}+ minutes "
                        f"with significant token consumption. Background agents without timeouts "
                        f"can run indefinitely. Set task timeouts in Cursor settings to prevent "
                        f"runaway background agent costs."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": long_sessions * 25,
                    "estimated_savings_label": "Set Cursor background agent timeouts to prevent runaway costs",
                    "evidence": {"long_running_sessions": long_sessions, "avg_duration_minutes": avg_dur},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CU-03 detection failed: %s", exc)
        return recs

    async def _detect_cu_max_mode_always_on(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CU-04 (nightly): All Cursor sessions using premium/MAX model tier."""
        rule = rule_map.get("DR-CU-04")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT count() AS total, countIf(lower(model) LIKE '%opus%') AS opus_count
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  {_CURSOR_FILTER}
                  AND toDate(timestamp) >= {{start_date:Date}}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                total, opus_count = int(row[0] or 0), int(row[1] or 0)
                if total < 20 or opus_count == 0:
                    continue
                opus_pct = int(opus_count / total * 100)
                if opus_pct < 80:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "cursor",
                    "title": rule.title,
                    "description": (
                        f"MAX/Opus mode was used for {opus_pct}% of your Cursor requests this week "
                        f"({opus_count}/{total}). MAX mode applies a 20% surcharge and uses the "
                        f"most expensive model. Keep it off by default — enable only when you "
                        f"specifically need 200+ tool calls or extended context."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(opus_count * 0.20 * 2 * 4),
                    "estimated_savings_label": "Disable MAX mode by default to avoid 20% surcharge",
                    "evidence": {"total_requests": total, "max_mode_requests": opus_count, "pct": opus_pct},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CU-04 detection failed: %s", exc)
        return recs

    async def _detect_cu_composer_simple_tasks(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CU-05 (nightly): Cursor Agent sessions with fewer than 5 tool calls."""
        rule = rule_map.get("DR-CU-05")
        if not rule:
            return []
        max_tool_calls = rule.threshold_config.get("max_tool_calls", 5)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT count() AS low_call_sessions
                FROM (
                    SELECT session_id, sum(tool_calls_count) AS total_calls
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      {_CURSOR_FILTER}
                      AND toDate(timestamp) >= {{start_date:Date}}
                    GROUP BY session_id
                    HAVING total_calls < {{max_calls:UInt32}} AND total_calls > 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "max_calls": max_tool_calls},
            )
            for row in rows.result_rows:
                low_call_sessions = int(row[0] or 0)
                if low_call_sessions < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "cursor",
                    "title": rule.title,
                    "description": (
                        f"{low_call_sessions} Cursor Agent sessions used fewer than "
                        f"{max_tool_calls} tool calls — these are simple tasks that Chat mode "
                        f"handles at a fraction of the cost. Agent mode carries full orchestration "
                        f"overhead even for single-file edits."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": low_call_sessions * 10,
                    "estimated_savings_label": "Use Chat mode for simple tasks to avoid Agent orchestration overhead",
                    "evidence": {
                        "low_tool_call_sessions": low_call_sessions,
                        "tool_call_threshold": max_tool_calls,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CU-05 detection failed: %s", exc)
        return recs

    async def _detect_cu_no_spend_limit(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CU-06 (nightly): High Cursor API billing suggesting no spend cap is set."""
        rule = rule_map.get("DR-CU-06")
        if not rule:
            return []
        min_spend_cents = rule.threshold_config.get("min_spend_cents", 1000)  # $10
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT sum(total_cost_cents) AS total_spend
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  {_CURSOR_FILTER}
                  AND toDate(timestamp) >= {{start_date:Date}}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                total_spend = int(row[0] or 0)
                if total_spend < min_spend_cents:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "cursor",
                    "title": rule.title,
                    "description": (
                        f"Your Cursor spend this week was ${total_spend / 100:.2f} "
                        f"with no spending cap detected. "
                        f"Set a hard spending limit in Cursor Settings → Account to prevent "
                        f"surprise overage bills when agents run longer than expected."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(total_spend * 0.2),
                    "estimated_savings_label": "Set a Cursor spend limit to prevent surprise overage bills",
                    "evidence": {"weekly_spend_cents": total_spend},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CU-06 detection failed: %s", exc)
        return recs
