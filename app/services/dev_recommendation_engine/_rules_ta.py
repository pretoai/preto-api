"""Third-Party Agent Platform rules — P1 nightly (DR-TA-01..06).
Copilot rules DR-CP-01..07 are stubs (is_active=False, awaiting provider API).
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _TARulesMixin:
    """Third-Party Agent Platform rules (DR-TA-01..06) + Copilot stubs (DR-CP-01..07)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_ta_agent_loop(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-TA-01 (nightly): Agent sent 10+ requests in a 5-minute window — heartbeat bug/loop."""
        rule = rule_map.get("DR-TA-01")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS loop_slots, max(req_count) AS max_burst
                FROM (
                    SELECT session_id, toStartOfFiveMinutes(timestamp) AS slot,
                           count() AS req_count
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id, slot
                    HAVING req_count > 10
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                loop_slots, max_burst = int(row[0] or 0), int(row[1] or 0)
                if loop_slots < 1:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your agent sent {max_burst} requests in a 5-minute window — "
                        f"a likely heartbeat bug or retry loop. "
                        f"Set loop detection or use a proxy with automatic pause. "
                        f"Point your agent at proxy.preto.ai for built-in loop detection."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": loop_slots * 50,
                    "estimated_savings_label": "Loop detection prevents runaway agent API costs",
                    "evidence": {"loop_time_slots": loop_slots, "max_burst_requests": max_burst},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("TA-01 detection failed: %s", exc)
        return recs

    async def _detect_ta_context_accumulation(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-TA-02 (nightly): Sessions where input tokens grow linearly (full history resent)."""
        rule = rule_map.get("DR-TA-02")
        if not rule:
            return []
        min_calls = rule.threshold_config.get("min_calls", 10)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS accumulating_sessions,
                       avg(total_input) AS avg_total_input
                FROM (
                    SELECT session_id,
                           sum(prompt_tokens) AS total_input,
                           count() AS turns,
                           max(prompt_tokens) AS max_turn_input,
                           min(prompt_tokens) AS min_turn_input
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING turns >= {min_calls:UInt32}
                       AND max_turn_input > min_turn_input * 3  -- input grew significantly
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_calls": min_calls},
            )
            for row in rows.result_rows:
                acc_sessions, avg_input = int(row[0] or 0), int(row[1] or 0)
                if acc_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{acc_sessions} sessions showed linearly growing input tokens — "
                        f"each call re-sent the full conversation history. "
                        f"Start fresh sessions regularly for long agent tasks. "
                        f"Average session consumed {avg_input // 1000}K input tokens total."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(avg_input * 0.00015 * acc_sessions * 0.5),
                    "estimated_savings_label": "Fresh sessions prevent history accumulation overhead",
                    "evidence": {
                        "accumulating_sessions": acc_sessions,
                        "avg_total_input_tokens": avg_input,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("TA-02 detection failed: %s", exc)
        return recs

    async def _detect_ta_subscription_vs_api(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-TA-03 (nightly): Third-party tool API billing when subscription may suffice."""
        rule = rule_map.get("DR-TA-03")
        if not rule:
            return []
        min_spend_cents = rule.threshold_config.get("min_spend_cents", 500)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT sum(total_cost_cents) AS api_spend,
                       count(DISTINCT tool_name) AS tools
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'proxy'
                  AND billing_mode = 'api_key'
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                api_spend, tools = int(row[0] or 0), int(row[1] or 0)
                if api_spend < min_spend_cents:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your third-party tools spent ${api_spend / 100:.2f} via API billing "
                        f"this week. Consider the 30% extra-usage bundle discount if you regularly "
                        f"exceed your subscription quota, or check if a higher subscription tier "
                        f"would be more cost-effective."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(api_spend * 0.3 * 4),
                    "estimated_savings_label": "Bundle discount saves 30% vs pay-as-you-go API billing",
                    "evidence": {"api_spend_cents": api_spend, "tools_involved": tools},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("TA-03 detection failed: %s", exc)
        return recs

    async def _detect_ta_no_multi_model_routing(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-TA-04 (nightly): All agent requests using the same expensive model."""
        rule = rule_map.get("DR-TA-04")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    uniqExact(model) AS distinct_models,
                    count() AS total_requests,
                    sum(total_cost_cents) AS total_cost,
                    anyLast(model) AS dominant_model
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'proxy'
                  AND toDate(timestamp) >= {start_date:Date}
                HAVING total_requests >= 20 AND distinct_models = 1
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                distinct_models, total_req, total_cost, model = (
                    int(row[0] or 0), int(row[1] or 0), int(row[2] or 0), str(row[3] or "")
                )
                if total_cost < 200 or "haiku" in model.lower():
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"All {total_req} agent requests used {model} — no routing to cheaper models. "
                        f"Routing routine tasks to Haiku saves ~60% on those requests. "
                        f"Point your agent at proxy.preto.ai for automatic cost-based routing."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(total_cost * 0.4 * 4),
                    "estimated_savings_label": "Multi-model routing saves ~60% by matching model to task complexity",
                    "evidence": {
                        "dominant_model": model,
                        "total_requests": total_req,
                        "total_cost_cents": total_cost,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("TA-04 detection failed: %s", exc)
        return recs

    async def _detect_ta_no_cost_proxy(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-TA-05 (nightly): Agent platform usage without any proxy monitoring."""
        rule = rule_map.get("DR-TA-05")
        if not rule:
            return []
        min_unmonitored = rule.threshold_config.get("min_unmonitored_requests", 50)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS direct_requests, sum(total_cost_cents) AS cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source NOT IN ('daemon', 'proxy')
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                direct_req, cost = int(row[0] or 0), int(row[1] or 0)
                if direct_req < min_unmonitored:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{direct_req} API calls were made without cost monitoring this week. "
                        f"Point your agent at proxy.preto.ai to enable tracking, budget caps, "
                        f"and automatic loop detection — at zero latency overhead."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(cost * 0.1 * 4),
                    "estimated_savings_label": "Add cost proxy for visibility and automatic budget enforcement",
                    "evidence": {"unmonitored_requests": direct_req, "cost_cents": cost},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("TA-05 detection failed: %s", exc)
        return recs

    async def _detect_ta_unmonitored_off_hours(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-TA-06 (nightly): Agent running 2+ hours overnight consuming $5+."""
        rule = rule_map.get("DR-TA-06")
        if not rule:
            return []
        min_cost_cents = rule.threshold_config.get("min_cost_cents", 500)
        min_duration_hours = rule.threshold_config.get("min_duration_hours", 2)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT count() AS overnight_sessions,
                       sum(cost) AS total_overnight_cost
                FROM (
                    SELECT session_id,
                           sum(total_cost_cents) AS cost,
                           dateDiff('hour', min(timestamp), max(timestamp)) AS dur_hours
                    FROM llm_requests
                    WHERE workspace_id = {{workspace_id:UInt32}}
                      AND toDate(timestamp) >= {{start_date:Date}}
                      AND toHour(timestamp) BETWEEN 21 AND 6
                    GROUP BY session_id
                    HAVING dur_hours >= {min_duration_hours} AND cost >= {{min_cost:UInt32}}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_cost": min_cost_cents},
            )
            for row in rows.result_rows:
                overnight_sessions, total_cost = int(row[0] or 0), int(row[1] or 0)
                if overnight_sessions < 1:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{overnight_sessions} agent session(s) ran overnight (21:00-06:00) "
                        f"for {min_duration_hours}+ hours, consuming ${total_cost / 100:.2f}. "
                        f"Set daily budget caps and timeouts for unattended sessions to prevent "
                        f"unexpected overnight burns."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": total_cost * 4,
                    "estimated_savings_label": "Budget caps and timeouts prevent overnight runaway agent costs",
                    "evidence": {
                        "overnight_sessions": overnight_sessions,
                        "total_cost_cents": total_cost,
                        "min_duration_hours": min_duration_hours,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("TA-06 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-CP-01..07 — Copilot Premium Request Rules (stubs — is_active=False)
    # Requires Copilot provider API integration (v2 feature).
    # ------------------------------------------------------------------

    async def _detect_cp_high_multiplier_simple(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CP-01 (stub): Copilot — high-multiplier model for simple tasks. Requires provider API."""
        return []

    async def _detect_cp_auto_model_not_enabled(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CP-02 (stub): Copilot — auto model selection not enabled. Requires provider API."""
        return []

    async def _detect_cp_code_review_every_commit(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CP-03 (stub): Copilot — code review on every commit. Requires provider API."""
        return []

    async def _detect_cp_confirmations_expensive_model(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CP-04 (stub): Copilot — confirmations on expensive models. Requires provider API."""
        return []

    async def _detect_cp_premium_exhausted_midmonth(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CP-05 (stub): Copilot — premium requests exhausted mid-month. Requires provider API."""
        return []

    async def _detect_cp_agent_loop_waste(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CP-06 (stub): Copilot — agent mode loop waste. Requires provider API."""
        return []

    async def _detect_cp_no_instructions_md(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CP-07 (stub): Copilot — no copilot-instructions.md. Requires provider API."""
        return []
