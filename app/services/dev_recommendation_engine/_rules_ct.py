"""Cross-Tool Pattern rules — P1 nightly (DR-CT-01..03)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _CTRulesMixin:
    """Cross-Tool Pattern detection rules (DR-CT-01..03)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_ct_tool_task_mismatch(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CT-01 (nightly): Expensive tool used for very lightweight tasks."""
        rule = rule_map.get("DR-CT-01")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    tool_name,
                    count() AS lightweight_requests,
                    sum(total_cost_cents) AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND total_tokens < 2000
                  AND completion_tokens < 100
                  AND tool_name != ''
                GROUP BY tool_name
                HAVING lightweight_requests >= 10
                ORDER BY total_cost DESC
                LIMIT 3
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                tool, count, cost = str(row[0]), int(row[1]), int(row[2])
                if cost < 50:  # Less than $0.50 total — not worth flagging
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": tool,
                    "title": rule.title,
                    "description": (
                        f"{tool} handled {count} very lightweight tasks (<2K tokens each) "
                        f"this week — costing ${cost / 100:.2f} total. "
                        f"For simple autocomplete, renaming, and formatting tasks, "
                        f"Copilot Free handles these at zero marginal cost."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": cost * 4,
                    "estimated_savings_label": f"Move lightweight {tool} tasks to free tools",
                    "evidence": {"tool": tool, "lightweight_requests": count, "cost_cents": cost},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CT-01 detection failed: %s", exc)
        return recs

    async def _detect_ct_duplicate_work_across_tools(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CT-02 (nightly): Same files accessed by multiple tools on the same day."""
        rule = rule_map.get("DR-CT-02")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count(DISTINCT f) AS shared_files,
                       count(DISTINCT tool_name) AS tools_involved
                FROM (
                    SELECT f, toDate(timestamp) AS day,
                           groupUniqArray(tool_name) AS tools
                    FROM llm_requests
                    ARRAY JOIN files_read AS f
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND toDate(timestamp) >= {start_date:Date}
                      AND length(files_read) > 0
                      AND tool_name != ''
                    GROUP BY f, day
                    HAVING length(tools) > 1
                )
                ARRAY JOIN tools AS tool_name
                HAVING shared_files >= 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                shared_files, tools_involved = int(row[0] or 0), int(row[1] or 0)
                if shared_files < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{shared_files} files were worked on by {tools_involved}+ different tools "
                        f"on the same day. Switching tools mid-task means rebuilding context "
                        f"from scratch in each tool. Pick one tool per file/task to avoid "
                        f"duplicate context costs."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": shared_files * 5,
                    "estimated_savings_label": "Reduce cross-tool context rebuilding by sticking to one tool per task",
                    "evidence": {"files_worked_by_multiple_tools": shared_files},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CT-02 detection failed: %s", exc)
        return recs

    async def _detect_ct_credit_burn_rate_projection(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CT-03 (nightly): Current burn rate projects quota exhaustion before month end."""
        rule = rule_map.get("DR-CT-03")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    count(DISTINCT toDate(timestamp)) AS active_days,
                    sum(total_cost_cents) AS period_spend,
                    sum(total_tokens) AS period_tokens
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                active_days, period_spend, period_tokens = (
                    int(row[0] or 0), int(row[1] or 0), int(row[2] or 0)
                )
                if active_days < 3 or period_spend < 500:  # Need some data and meaningful spend
                    continue
                daily_avg_cents = period_spend // max(active_days, 1)
                monthly_projection = daily_avg_cents * 30
                if monthly_projection < 2000:  # Only flag if projection > $20/month
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"At your current pace (${daily_avg_cents / 100:.2f}/day average), "
                        f"you're projected to spend ${monthly_projection / 100:.2f} this month. "
                        f"If you're on a subscription plan, check whether your API key is "
                        f"overriding your subscription billing."
                    ),
                    "severity": "medium" if monthly_projection > 5000 else "low",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Monitor burn rate to avoid unexpected month-end bills",
                    "evidence": {
                        "active_days": active_days,
                        "period_spend_cents": period_spend,
                        "daily_avg_cents": daily_avg_cents,
                        "monthly_projection_cents": monthly_projection,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CT-03 detection failed: %s", exc)
        return recs
