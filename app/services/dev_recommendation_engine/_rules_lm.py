"""Local Model rules — P2 weekly (DR-LM-01..02)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _LMRulesMixin:
    """Local Model detection rules (DR-LM-01..02)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_lm_paid_api_simple_tasks(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-LM-01 (weekly): Paid API used for many small, single-turn requests — local model candidate."""
        rule = rule_map.get("DR-LM-01")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS trivial_requests,
                       sum(total_cost_cents) AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND total_tokens < 1000
                  AND completion_tokens < 200
                  AND turn_number = 1
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                trivial_requests, total_cost = int(row[0] or 0), int(row[1] or 0)
                if trivial_requests < 20 or total_cost < 100:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{trivial_requests} single-turn requests used fewer than 1,000 tokens each "
                        f"— costing ${total_cost / 100:.2f} total. Tasks this simple (autocomplete, "
                        f"short Q&A, simple transforms) run well on local models like Ollama/Qwen "
                        f"at zero API cost. Route simple tasks locally, reserve the API for "
                        f"complex reasoning and multi-step agentic work."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(total_cost * 0.7 * 4),
                    "estimated_savings_label": "Route simple single-turn tasks to a local model (Ollama, Qwen)",
                    "evidence": {
                        "trivial_requests": trivial_requests,
                        "total_cost_cents": total_cost,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("LM-01 detection failed: %s", exc)
        return recs

    async def _detect_lm_gemini_not_used(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-LM-02 (weekly): High spend but no Gemini Flash/free-tier usage detected."""
        rule = rule_map.get("DR-LM-02")
        if not rule:
            return []
        min_spend_cents = rule.threshold_config.get("min_spend_cents", 1000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    sum(total_cost_cents) AS total_spend,
                    countIf(lower(model) LIKE '%gemini%' OR lower(model) LIKE '%flash%') AS gemini_requests,
                    count() AS total_requests
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                total_spend = int(row[0] or 0)
                gemini_requests = int(row[1] or 0)
                total_requests = int(row[2] or 0)
                if total_spend < min_spend_cents or total_requests < 20:
                    continue
                if gemini_requests > total_requests * 0.05:
                    continue  # Already using Gemini
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"You spent ${total_spend / 100:.2f} this period with no Gemini Flash usage. "
                        f"Gemini 1.5 Flash has a generous free tier (15 RPM, 1M tokens/day) and "
                        f"is competitive for summarization, simple edits, and explanation tasks. "
                        f"Mixing in Gemini Flash for lower-stakes work can cut costs significantly."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(total_spend * 0.2 * 4),
                    "estimated_savings_label": "Use Gemini Flash free tier for low-stakes summarization and explanation",
                    "evidence": {
                        "total_spend_cents": total_spend,
                        "gemini_requests": gemini_requests,
                        "total_requests": total_requests,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("LM-02 detection failed: %s", exc)
        return recs
