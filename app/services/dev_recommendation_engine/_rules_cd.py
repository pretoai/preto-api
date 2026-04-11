"""CI/CD rules — P2 weekly (DR-CD-01..03)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _CDRulesMixin:
    """CI/CD detection rules (DR-CD-01..03)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_cd_headless_mode_not_used(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CD-01 (weekly): Automated sessions (off-hours, high tool calls) with verbose completion output."""
        rule = rule_map.get("DR-CD-01")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS verbose_auto_sessions,
                       sum(total_cost_cents) AS total_cost
                FROM (
                    SELECT session_id,
                           sum(completion_tokens) AS output_tokens,
                           sum(tool_calls_count) AS total_calls,
                           sum(total_cost_cents) AS total_cost_cents,
                           min(toHour(timestamp)) AS start_hour
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING total_calls >= 10
                      AND output_tokens > 5000
                      AND (start_hour < 6 OR start_hour > 22)
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                verbose_auto_sessions, total_cost = int(row[0] or 0), int(row[1] or 0)
                if verbose_auto_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{verbose_auto_sessions} automated (off-hours) sessions produced "
                        f"very verbose output despite running as scripts. In CI/CD pipelines, "
                        f"use `--output-format stream-json` or headless mode to suppress "
                        f"formatted prose output — you only need tool results, not narrative."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(total_cost * 0.3 * 4),
                    "estimated_savings_label": "Use --output-format stream-json in CI/CD to reduce prose output tokens",
                    "evidence": {
                        "verbose_automated_sessions": verbose_auto_sessions,
                        "total_cost_cents": total_cost,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CD-01 detection failed: %s", exc)
        return recs

    async def _detect_cd_auto_sessions_no_safeguards(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CD-02 (weekly): High-cost automated sessions with no apparent max-turns limit."""
        rule = rule_map.get("DR-CD-02")
        if not rule:
            return []
        min_cost_cents = rule.threshold_config.get("min_cost_cents", 200)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS high_cost_auto_sessions,
                       sum(session_cost) AS total_cost,
                       max(session_turns) AS max_turns
                FROM (
                    SELECT session_id,
                           count() AS session_turns,
                           sum(total_cost_cents) AS session_cost,
                           min(toHour(timestamp)) AS start_hour
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING session_cost >= {min_cost:UInt32}
                      AND session_turns > 20
                      AND (start_hour < 7 OR start_hour > 21)
                )
                HAVING high_cost_auto_sessions >= 2
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "min_cost": min_cost_cents,
                },
            )
            for row in rows.result_rows:
                auto_sessions = int(row[0] or 0)
                total_cost = int(row[1] or 0)
                max_turns = int(row[2] or 0)
                if auto_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{auto_sessions} automated sessions ran 20+ turns each "
                        f"(max {max_turns} turns), costing ${total_cost / 100:.2f} total. "
                        f"Without `--max-turns`, automated Claude sessions have no ceiling. "
                        f"Add `--max-turns 15` and `--disallowedTools Edit` safeguards to "
                        f"prevent runaway CI costs."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": int(total_cost * 0.4 * 4),
                    "estimated_savings_label": "Add --max-turns limit to automated Claude sessions in CI",
                    "evidence": {
                        "high_cost_auto_sessions": auto_sessions,
                        "total_cost_cents": total_cost,
                        "max_turns_observed": max_turns,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CD-02 detection failed: %s", exc)
        return recs

    async def _detect_cd_interactive_mode_in_ci(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CD-03 (weekly): Sessions with very long average gap between turns — likely interactive mode in CI."""
        rule = rule_map.get("DR-CD-03")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS slow_auto_sessions,
                       avg(avg_gap_sec) AS avg_gap
                FROM (
                    SELECT session_id,
                           count() AS turns,
                           avg(
                               dateDiff('second',
                                   lagInFrame(timestamp, 1, timestamp) OVER (
                                       PARTITION BY session_id ORDER BY turn_number
                                   ),
                                   timestamp
                               )
                           ) AS avg_gap_sec,
                           sum(tool_calls_count) AS total_calls,
                           min(toHour(timestamp)) AS start_hour
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING turns >= 5
                      AND avg_gap_sec > 120
                      AND total_calls >= 5
                      AND (start_hour < 7 OR start_hour > 21)
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                slow_sessions = int(row[0] or 0)
                avg_gap = int(row[1] or 0)
                if slow_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{slow_sessions} automated sessions had {avg_gap}+ second average gaps "
                        f"between turns — a sign of interactive prompting in CI. "
                        f"Interactive sessions in CI pipelines waste runner minutes waiting. "
                        f"Use `claude --print` (non-interactive) or `--no-interactive` for CI jobs "
                        f"to process all turns without human pause."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": slow_sessions * 20,
                    "estimated_savings_label": "Use --print (non-interactive) mode in CI/CD pipelines",
                    "evidence": {
                        "slow_auto_sessions": slow_sessions,
                        "avg_turn_gap_seconds": avg_gap,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CD-03 detection failed: %s", exc)
        return recs
