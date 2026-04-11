"""Image / Vision rules — P2 weekly (DR-IV-01..02)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _IVRulesMixin:
    """Image/Vision detection rules (DR-IV-01..02)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_iv_screenshot_not_text(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-IV-01 (weekly): High image token counts alongside very low text tokens — likely error screenshots."""
        rule = rule_map.get("DR-IV-01")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            # Proxy: requests where image_tokens >> text_context_tokens
            # image_tokens is available on llm_requests; high image + low text = screenshot of text
            rows = execute_query(
                """
                SELECT count() AS screenshot_requests,
                       sum(total_cost_cents) AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND image_tokens > 500
                  AND prompt_tokens < image_tokens * 2
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                screenshot_requests, total_cost = int(row[0] or 0), int(row[1] or 0)
                if screenshot_requests < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{screenshot_requests} requests used images where text context was minimal "
                        f"— likely screenshots of error messages or log output. "
                        f"Images of text are 3-5x more expensive than pasting the text directly. "
                        f"Copy error messages and stack traces as plain text instead of screenshots."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(total_cost * 0.6 * 4),
                    "estimated_savings_label": "Paste error text directly instead of sending screenshots",
                    "evidence": {
                        "screenshot_style_requests": screenshot_requests,
                        "total_cost_cents": total_cost,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("IV-01 detection failed: %s", exc)
        return recs

    async def _detect_iv_uncropped_screenshots(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-IV-02 (weekly): Very high image token counts suggesting full-screen screenshots."""
        rule = rule_map.get("DR-IV-02")
        if not rule:
            return []
        min_image_tokens = rule.threshold_config.get("min_image_tokens", 2000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS large_image_requests,
                       avg(image_tokens) AS avg_image_tokens,
                       sum(total_cost_cents) AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND image_tokens >= {min_image_tokens:UInt32}
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "min_image_tokens": min_image_tokens,
                },
            )
            for row in rows.result_rows:
                large_image_requests = int(row[0] or 0)
                avg_image_tokens = int(row[1] or 0)
                total_cost = int(row[2] or 0)
                if large_image_requests < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{large_image_requests} requests sent very large images "
                        f"(avg {avg_image_tokens:,} image tokens each). Full-screen screenshots "
                        f"are expensive — Claude only needs the relevant UI region. "
                        f"Crop screenshots to just the area you're asking about: "
                        f"a 400×300 crop costs roughly 4x less than a 1920×1080 full-screen."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(total_cost * 0.5 * 4),
                    "estimated_savings_label": "Crop screenshots to the relevant region before sending",
                    "evidence": {
                        "large_image_requests": large_image_requests,
                        "avg_image_tokens": avg_image_tokens,
                        "total_cost_cents": total_cost,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("IV-02 detection failed: %s", exc)
        return recs
