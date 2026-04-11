"""Peak timing detection methods for DevRecommendationEngine."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any, TYPE_CHECKING

from sqlalchemy import func
from app.models.workspace_member import WorkspaceMember

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)



class _PTRulesMixin:
    """Peak hours and timing detection rules (DR-PT-01 to DR-PT-08)."""

    db: AsyncSession  # set by DevRecommendationEngine.__init__
    _active_session_ids: list[str]  # set by DevRecommendationEngine.__init__

    # Provided by _HelpersMixin — declared here for type checker awareness
    def _session_id_filter(self) -> str: ...  # type: ignore[empty-body]
    def _make_rec(self, rule: DevRecommendationRule, *, start_date: date, end_date: date, **kwargs: Any) -> dict[str, Any]: ...  # type: ignore[empty-body]

    async def _detect_pt_peak_hour_work(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-01 (nightly): 60%+ of tokens consumed during peak hours."""
        rule = rule_map.get("DR-PT-01")
        if not rule:
            return []
        threshold_pct = rule.threshold_config.get("peak_usage_pct_threshold", 60)
        peak_start = rule.threshold_config.get("peak_utc_start", 12)
        peak_end = rule.threshold_config.get("peak_utc_end", 18)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT workspace_id,
                       sumIf(total_tokens, toHour(timestamp) BETWEEN {ps:UInt8} AND {pe:UInt8}
                             AND toDayOfWeek(timestamp) BETWEEN 1 AND 5) AS peak_tokens,
                       sum(total_tokens) AS total_tokens
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                GROUP BY workspace_id
                HAVING total_tokens > 0
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "ps": peak_start, "pe": peak_end},
            )
            for row in rows.result_rows:
                _, peak_tok, total_tok = row
                peak_pct = int(peak_tok) / max(int(total_tok), 1) * 100
                if peak_pct >= threshold_pct:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"{peak_pct:.0f}% of your credits this week were consumed during "
                            f"peak hours (8am–2pm ET weekdays). Session limits are consumed "
                            f"35-40% faster during peak. Shift heavy work to after 2pm ET."
                        ),
                        "severity": "high" if peak_pct >= 80 else "medium",
                        "estimated_savings_cents_monthly": int(peak_pct) * 15,
                        "estimated_savings_label": f"Shifting to off-peak could save ~{int((peak_pct-60)*0.4)}% of weekly credits",
                        "evidence": {"peak_usage_pct": round(peak_pct, 1),
                                     "peak_tokens": int(peak_tok), "total_tokens": int(total_tok)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("PT-01 detection failed: %s", exc)
        return recs


    async def _detect_pt_offpeak_unaware(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-02 (weekly): 70%+ weekday usage during peak hours over 14 days."""
        rule = rule_map.get("DR-PT-02")
        if not rule:
            return []
        threshold = rule.threshold_config.get("peak_ratio_threshold", 0.7)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT workspace_id,
                       countIf(toHour(timestamp) BETWEEN 12 AND 18) AS peak_events,
                       count() AS total_events
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND toDayOfWeek(timestamp) BETWEEN 1 AND 5
                GROUP BY workspace_id
                HAVING total_events >= 20
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                _, peak_ev, total_ev = row
                ratio = int(peak_ev) / max(int(total_ev), 1)
                if ratio >= threshold:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"{ratio*100:.0f}% of your weekday usage is during peak hours "
                            f"(8am–2pm ET). Even shifting 2-3 heavy sessions/week to after "
                            f"2pm ET can save 20-30% of credits through less throttling."
                        ),
                        "severity": "medium",
                        "estimated_savings_cents_monthly": 200,
                        "estimated_savings_label": "Schedule shift could save 20-30% of weekly credits",
                        "evidence": {"peak_event_ratio": round(ratio, 3),
                                     "peak_events": int(peak_ev), "total_events": int(total_ev)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("PT-02 detection failed: %s", exc)
        return recs


    async def _detect_pt_peak_cache_rebuild(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-03 (session-end): First turn has high cache_write, low cache_read during peak."""
        rule = rule_map.get("DR-PT-03")
        if not rule:
            return []
        min_writes = rule.threshold_config.get("min_cache_writes", 5000)
        max_reads = rule.threshold_config.get("max_cache_reads", 1000)
        sf = self._session_id_filter()
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                f"""
                SELECT session_id, anyLast(tool_name),
                       minIf(cache_write_tokens, session_turn_number <= 1) AS first_turn_writes,
                       minIf(cache_read_tokens, session_turn_number <= 1)  AS first_turn_reads,
                       min(toHour(timestamp))                              AS start_hour_utc
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                GROUP BY session_id
                HAVING first_turn_writes > {{min_writes:UInt32}}
                   AND first_turn_reads < {{max_reads:UInt32}}
                   AND start_hour_utc BETWEEN 12 AND 18
                ORDER BY first_turn_writes DESC
                LIMIT 10
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "min_writes": min_writes, "max_reads": max_reads},
            )
            for row in rows.result_rows:
                sid, tool, writes, reads, start_hour = row
                recs.append({
                    "rule_id": rule.id, "tool_name": tool or "", "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"This session started with a full cache rebuild during peak hours "
                        f"({int(writes):,} cache write tokens). Cache rebuilds cost 12.5x more "
                        f"than cache reads. Start fresh sessions with handoff notes during peak."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(writes) // 50,
                    "estimated_savings_label": "Cache rebuild costs 12.5x more than cache reads",
                    "evidence": {"session_id": sid, "cache_write_tokens": int(writes),
                                 "cache_read_tokens": int(reads), "start_hour_utc": int(start_hour)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("PT-03 detection failed: %s", exc)
        return recs


    async def _detect_pt_team_peak_collision(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-04 (nightly): 3+ workspace members active simultaneously."""
        rule = rule_map.get("DR-PT-04")
        if not rule:
            return []
        min_devs = rule.threshold_config.get("min_active_devs", 3)
        recs: list[dict[str, Any]] = []
        try:
            # Check workspace has enough members first
            from sqlalchemy import func
            from app.models.workspace_member import WorkspaceMember
            count_result = await self.db.execute(
                select(func.count()).where(WorkspaceMember.workspace_id == workspace_id)
            )
            member_count = count_result.scalar_one_or_none() or 0
            if member_count < min_devs:
                return []

            # Count concurrent sessions per hour as proxy for concurrent developers.
            # uniqExact(tool_name) was wrong: one dev can use multiple tools in the same hour.
            # uniqExact(session_id) counts distinct active sessions — each developer's daemon
            # runs in its own session, so concurrent sessions ≈ concurrent developers.
            rows = execute_query(
                """
                SELECT toStartOfHour(timestamp) AS hour_slot,
                       uniqExact(session_id)    AS concurrent_sessions,
                       sum(total_tokens)         AS total_tokens
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                GROUP BY hour_slot
                HAVING concurrent_sessions >= {min_devs:UInt32}
                ORDER BY total_tokens DESC
                LIMIT 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_devs": min_devs},
            )
            if rows.result_rows:
                collision_count = len(rows.result_rows)
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your team had {collision_count} hours this week where {min_devs}+ "
                        f"developers were active simultaneously. Shared org rate limits are "
                        f"consumed faster when everyone codes at once. Stagger heavy sessions."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": collision_count * 50,
                    "estimated_savings_label": "Staggered team usage reduces rate-limit hits by 20-30%",
                    "evidence": {"collision_hours": collision_count, "min_concurrent_sessions": min_devs,
                                 "workspace_members": member_count},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("PT-04 detection failed: %s", exc)
        return recs


    async def _detect_pt_weekend_efficiency(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-05 (weekly): Weekend sessions 25%+ more efficient than weekday."""
        rule = rule_map.get("DR-PT-05")
        if not rule:
            return []
        eff_diff = rule.threshold_config.get("efficiency_diff_pct", 25)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    if(toDayOfWeek(timestamp) IN (6, 7), 'weekend', 'weekday') AS day_type,
                    avg(total_tokens)      AS avg_tokens,
                    avg(cache_read_tokens / nullIf(total_tokens, 0)) AS avg_cache_rate,
                    count(DISTINCT session_id) AS sessions
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND session_id != ''
                GROUP BY day_type
                HAVING sessions >= 3
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            data: dict[str, dict] = {}
            for row in rows.result_rows:
                day_type, avg_tok, avg_cache, sessions = row
                data[day_type] = {"avg_tokens": float(avg_tok), "avg_cache": float(avg_cache or 0),
                                  "sessions": int(sessions)}

            if "weekday" in data and "weekend" in data:
                wd = data["weekday"]
                we = data["weekend"]
                token_diff_pct = (wd["avg_tokens"] - we["avg_tokens"]) / max(wd["avg_tokens"], 1) * 100
                if token_diff_pct >= eff_diff:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"Weekend sessions use {token_diff_pct:.0f}% fewer tokens than weekday "
                            f"sessions (avg {int(we['avg_tokens']):,} vs {int(wd['avg_tokens']):,}). "
                            f"Less peak-hour throttling and better cache performance on weekends."
                        ),
                        "severity": "low",
                        "estimated_savings_cents_monthly": int(token_diff_pct) * 5,
                        "estimated_savings_label": f"Weekend sessions are {token_diff_pct:.0f}% more efficient",
                        "evidence": {"weekday_avg_tokens": int(wd["avg_tokens"]),
                                     "weekend_avg_tokens": int(we["avg_tokens"]),
                                     "token_diff_pct": round(token_diff_pct, 1)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("PT-05 detection failed: %s", exc)
        return recs


    async def _detect_pt_peak_cache_drop(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-06 (nightly): Cache hit rate 20%+ lower during peak vs off-peak."""
        rule = rule_map.get("DR-PT-06")
        if not rule:
            return []
        drop_threshold = rule.threshold_config.get("cache_rate_drop_pct", 20)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    if(toHour(timestamp) BETWEEN 12 AND 18
                       AND toDayOfWeek(timestamp) BETWEEN 1 AND 5,
                       'peak', 'offpeak') AS period,
                    avg(cache_read_tokens / nullIf(cache_read_tokens + prompt_tokens, 0)) AS avg_cache_rate
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND cache_read_tokens + prompt_tokens > 0
                GROUP BY period
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            data: dict[str, float] = {}
            for row in rows.result_rows:
                period, rate = row
                data[period] = float(rate or 0)

            if "peak" in data and "offpeak" in data:
                diff_pct = (data["offpeak"] - data["peak"]) * 100
                if diff_pct >= drop_threshold:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"Cache hit rate drops {diff_pct:.0f}% during peak hours "
                            f"({data['peak']*100:.0f}% peak vs {data['offpeak']*100:.0f}% off-peak). "
                            f"Run /compact before stepping away and keep sessions active during peak."
                        ),
                        "severity": "medium",
                        "estimated_savings_cents_monthly": int(diff_pct) * 20,
                        "estimated_savings_label": f"{diff_pct:.0f}% cache rate drop = ~{int(diff_pct*1.25):.0f}% higher cost during peak",
                        "evidence": {"peak_cache_rate_pct": round(data["peak"] * 100, 1),
                                     "offpeak_cache_rate_pct": round(data["offpeak"] * 100, 1),
                                     "drop_pct": round(diff_pct, 1)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("PT-06 detection failed: %s", exc)
        return recs


    async def _detect_pt_quota_timing(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-07 (nightly): Sessions hitting rate limits or context ceiling consistently.

        Two signals are combined:
        1. Sessions where context_window_pct reached >= 90% at any turn (quota exhaustion proxy).
        2. Sessions that received 429 rate-limit responses (direct quota hit evidence).

        When plan_type is 'subscription' we know the dev is on a monthly quota plan, so the
        "schedule heavy tasks right after reset" advice is concrete. For API-key billing the
        advice becomes "break tasks into smaller sessions."
        """
        rule = rule_map.get("DR-PT-07")
        if not rule:
            return []
        exhaustion_count = rule.threshold_config.get("exhaustion_count", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    count(DISTINCT session_id)                         AS exhausted_sessions,
                    countIf(has_rate_limit AND peak_pct >= 90)         AS both_signals,
                    anyLast(plan_type)                                 AS plan_type
                FROM (
                    SELECT
                        session_id,
                        max(context_window_pct)                        AS peak_pct,
                        countIf(status = 429) > 0                      AS has_rate_limit,
                        anyLast(plan_type)                             AS plan_type
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING peak_pct >= 90 OR has_rate_limit
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                exhausted, both_signals, plan_type = int(row[0]), int(row[1]), str(row[2] or "")
                if exhausted < exhaustion_count:
                    continue
                is_subscription = plan_type == "subscription"
                advice = (
                    "Plan your heaviest tasks right after your subscription resets "
                    "(typically on the 1st of the month) for maximum available capacity."
                    if is_subscription
                    else "Break long tasks into shorter focused sessions to avoid hitting context ceilings."
                )
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{exhausted} sessions this week hit quota limits "
                        f"({'rate-limited + ' if both_signals else ''}context at 90%+). "
                        f"{advice}"
                    ),
                    "severity": "high" if both_signals > 0 else "medium",
                    "estimated_savings_cents_monthly": exhausted * 30,
                    "estimated_savings_label": "Quota timing optimization stretches weekly credits",
                    "evidence": {
                        "sessions_near_limit": exhausted,
                        "sessions_rate_limited_and_full": both_signals,
                        "exhaustion_threshold_pct": 90,
                        "plan_type": plan_type,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("PT-07 detection failed: %s", exc)
        return recs


    async def _detect_pt_shared_claude_usage(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PT-08 (nightly): Daemon events AND non-daemon events on the same days."""
        rule = rule_map.get("DR-PT-08")
        if not rule:
            return []
        min_days = rule.threshold_config.get("min_days_shared", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count(DISTINCT day) AS shared_days
                FROM (
                    SELECT toDate(timestamp) AS day
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY day
                    HAVING countIf(source = 'daemon') > 0
                       AND countIf(source != 'daemon') > 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                shared_days = int(row[0])
                if shared_days >= min_days:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"Claude Code and Claude.ai chat were both used on {shared_days} "
                            f"days this week. Your subscription quota is shared — chatting on "
                            f"Claude.ai eats into your Claude Code credits. Use free alternatives "
                            f"for non-coding tasks."
                        ),
                        "severity": "medium",
                        "estimated_savings_cents_monthly": shared_days * 25,
                        "estimated_savings_label": "Separating coding and chat Claude usage preserves coding credits",
                        "evidence": {"shared_usage_days": shared_days},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("PT-08 detection failed: %s", exc)
        return recs

    # ── Multi-Account & Billing ────────────────────────────────────────────────

