"""Cache Optimization rules — P1 nightly (DR-CA-01..03)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _CARulesMixin:
    """Cache Optimization detection rules (DR-CA-01..03)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    # ------------------------------------------------------------------
    # DR-CA-01 — Rule 21: Cache Busting from Inactivity
    # ------------------------------------------------------------------

    async def _detect_ca_cache_busting_inactivity(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CA-01 (nightly): 3+ cache rebuilds triggered by 5+ minute pauses."""
        rule = rule_map.get("DR-CA-01")
        if not rule:
            return []
        min_busts = rule.threshold_config.get("min_busts", 3)
        gap_seconds = rule.threshold_config.get("gap_seconds", 300)
        min_write = rule.threshold_config.get("min_cache_write_tokens", 3000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS bust_count,
                       avg(cache_write_tokens) AS avg_write_tokens,
                       avg(gap_sec) / 60.0 AS avg_gap_min
                FROM (
                    SELECT session_id, turn_number,
                           cache_write_tokens,
                           dateDiff('second',
                               lagInFrame(timestamp, 1, timestamp) OVER (
                                   PARTITION BY session_id ORDER BY turn_number),
                               timestamp) AS gap_sec
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND cache_write_tokens > {min_write:UInt32}
                )
                HAVING gap_sec > {gap_seconds:UInt32}
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_write": min_write, "gap_seconds": gap_seconds},
            )
            for row in rows.result_rows:
                bust_count, avg_write, avg_gap_min = int(row[0]), int(row[1] or 0), float(row[2] or 0)
                if bust_count >= min_busts:
                    extra_tokens = bust_count * avg_write  # 1.25x vs 0.1x = ~1.15x overhead per rebuild
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"{bust_count} cache rebuilds triggered by pauses averaging "
                            f"{avg_gap_min:.0f} minutes this week. "
                            f"Anthropic's prompt cache expires after 5 minutes (API) or "
                            f"1 hour (Max subscribers). Each rebuild costs 1.25x the normal rate. "
                            f"Run /compact before stepping away to preserve context cheaply."
                        ),
                        "severity": "medium",
                        "estimated_savings_cents_monthly": int(extra_tokens * 0.00015 * 4),
                        "estimated_savings_label": f"Avoiding {bust_count} cache rebuilds/week saves tokens at 1.25x rate",
                        "evidence": {
                            "bust_count": bust_count,
                            "avg_cache_write_tokens": avg_write,
                            "avg_gap_minutes": round(avg_gap_min, 1),
                            "gap_threshold_seconds": gap_seconds,
                        },
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("CA-01 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-CA-02 — Rule 22: Low Cache Hit Rate
    # ------------------------------------------------------------------

    async def _detect_ca_low_cache_hit_rate(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CA-02 (nightly): Average cache hit rate below 50%."""
        rule = rule_map.get("DR-CA-02")
        if not rule:
            return []
        min_rate_threshold = rule.threshold_config.get("min_cache_hit_rate_pct", 50)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    sum(cache_read_tokens) AS total_cache_reads,
                    sum(prompt_tokens) AS total_input,
                    100.0 * sum(cache_read_tokens) / nullIf(sum(cache_read_tokens) + sum(prompt_tokens), 0) AS hit_rate_pct,
                    count(DISTINCT session_id) AS sessions
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                total_reads, total_input, hit_rate, sessions = (
                    int(row[0] or 0), int(row[1] or 0), float(row[2] or 0), int(row[3] or 0)
                )
                if sessions < 5 or (total_reads + total_input) < 10000:
                    continue
                if hit_rate < min_rate_threshold:
                    savings_pct = int((85 - hit_rate) / 85 * 100) if hit_rate < 85 else 0
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"Your average cache hit rate is {hit_rate:.0f}% — "
                            f"top developers average 85%+. With 90% cache hits, a $10 session "
                            f"costs only $1.90. Common causes: frequent model switching, "
                            f"long pauses (cache expires), or using /clear too often. "
                            f"Keep sessions focused and avoid mid-session model switches."
                        ),
                        "severity": "high" if hit_rate < 30 else "medium",
                        "estimated_savings_cents_monthly": int(total_input * 0.00015 * savings_pct / 100 * 4),
                        "estimated_savings_label": f"Improving to 85% hit rate saves ~{savings_pct}% of input token costs",
                        "evidence": {
                            "cache_hit_rate_pct": round(hit_rate, 1),
                            "total_cache_read_tokens": total_reads,
                            "total_input_tokens": total_input,
                            "sessions_analyzed": sessions,
                        },
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("CA-02 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-CA-03 — Rule 23: Cache-Breaking Pattern Mid-Session
    # ------------------------------------------------------------------

    async def _detect_ca_cache_break_mid_session(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CA-03 (nightly): 3+ mid-session cache breaks (hot→cold) this week."""
        rule = rule_map.get("DR-CA-03")
        if not rule:
            return []
        min_breaks = rule.threshold_config.get("min_breaks", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS break_count,
                       groupArray(3)(session_id) AS example_sessions
                FROM (
                    SELECT session_id, turn_number,
                           cache_read_tokens AS current_cache,
                           lagInFrame(cache_read_tokens, 1, 0) OVER (
                               PARTITION BY session_id ORDER BY turn_number) AS prev_cache
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                )
                WHERE prev_cache > 5000 AND current_cache < 500
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                break_count, _examples = int(row[0]), row[1]
                if break_count >= min_breaks:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"Your cache broke mid-session {break_count} times this week "
                            f"(cache dropped from >5K to <500 reads in one turn). "
                            f"Common triggers: switching models (/model opus → sonnet), "
                            f"toggling MCP servers, or changing system prompt wording. "
                            f"Decide your model and MCP config before starting a session."
                        ),
                        "severity": "medium",
                        "estimated_savings_cents_monthly": break_count * 20,
                        "estimated_savings_label": "Avoid mid-session cache breaks — each costs a full cache rebuild",
                        "evidence": {"mid_session_cache_breaks": break_count},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("CA-03 detection failed: %s", exc)
        return recs
