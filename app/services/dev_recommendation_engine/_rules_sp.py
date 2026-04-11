"""Session Persistence rules — P2 weekly (DR-SP-01..02)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _SPRulesMixin:
    """Session Persistence detection rules (DR-SP-01..02)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_sp_failed_experiment_context(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-SP-01 (weekly): Sessions with 3+ direction changes (output drops 50%+) in 15+ turn sessions."""
        rule = rule_map.get("DR-SP-01")
        if not rule:
            return []
        min_turns = rule.threshold_config.get("min_turns", 15)
        min_direction_changes = rule.threshold_config.get("min_direction_changes", 3)
        recs: list[dict[str, Any]] = []
        try:
            # Use window function to detect output-token drops within a session
            rows = execute_query(
                """
                SELECT count() AS churning_sessions,
                       sum(session_cost) AS total_cost
                FROM (
                    SELECT session_id,
                           count() AS turns,
                           sum(total_cost_cents) AS session_cost,
                           countIf(
                               completion_tokens < prev_output * 0.5
                               AND prev_output > 200
                           ) AS direction_changes
                    FROM (
                        SELECT session_id,
                               turn_number,
                               completion_tokens,
                               total_cost_cents,
                               lagInFrame(completion_tokens, 1, 0) OVER (
                                   PARTITION BY session_id ORDER BY turn_number
                               ) AS prev_output
                        FROM llm_requests
                        WHERE workspace_id = {workspace_id:UInt32}
                          AND source = 'daemon'
                          AND toDate(timestamp) >= {start_date:Date}
                    )
                    GROUP BY session_id
                    HAVING turns >= {min_turns:UInt32}
                      AND direction_changes >= {min_changes:UInt32}
                )
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "min_turns": min_turns,
                    "min_changes": min_direction_changes,
                },
            )
            for row in rows.result_rows:
                churning_sessions, total_cost = int(row[0] or 0), int(row[1] or 0)
                if churning_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{churning_sessions} long sessions had repeated direction reversals "
                        f"— output tokens spiked then crashed multiple times. This pattern "
                        f"indicates failed experiments where context accumulates but progress "
                        f"doesn't. Start a fresh session when an approach isn't working; "
                        f"don't keep re-prompting in the same context."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(total_cost * 0.4 * 4),
                    "estimated_savings_label": "Start fresh sessions when experiments fail instead of continuing in same context",
                    "evidence": {
                        "churning_sessions": churning_sessions,
                        "total_cost_cents": total_cost,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("SP-01 detection failed: %s", exc)
        return recs

    async def _detect_sp_domain_switching(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-SP-02 (weekly): Sessions spanning multiple project_hashes — domain switching mid-session."""
        rule = rule_map.get("DR-SP-02")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS domain_switch_sessions,
                       avg(distinct_projects) AS avg_projects_per_session
                FROM (
                    SELECT session_id,
                           uniqExact(project_hash) AS distinct_projects,
                           sum(total_cost_cents) AS cost
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND project_hash != ''
                    GROUP BY session_id
                    HAVING distinct_projects >= 2
                )
                HAVING domain_switch_sessions >= 3
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                switch_sessions = int(row[0] or 0)
                avg_projects = float(row[1] or 0)
                if switch_sessions < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{switch_sessions} sessions spanned {avg_projects:.1f} different projects "
                        f"on average — switching domains mid-session. Each domain switch forces "
                        f"Claude to carry irrelevant context from the previous project. "
                        f"Use separate Claude sessions for separate repositories or domains."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": switch_sessions * 12,
                    "estimated_savings_label": "Use separate sessions per project to avoid cross-domain context bleed",
                    "evidence": {
                        "domain_switch_sessions": switch_sessions,
                        "avg_projects_per_session": round(avg_projects, 1),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("SP-02 detection failed: %s", exc)
        return recs
