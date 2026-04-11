"""Original P0 rules detection methods for DevRecommendationEngine."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any, TYPE_CHECKING

from collections import defaultdict

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

MIN_SESSIONS_FOR_RULES = 5  # re-exported for mixin use


class _P0RulesMixin:
    """Original 29 P0 detection rules (cost, quota, sessions, cache)."""

    db: AsyncSession  # set by DevRecommendationEngine.__init__
    _active_session_ids: list[str]  # set by DevRecommendationEngine.__init__

    # Provided by _HelpersMixin — declared here for type checker awareness
    def _session_id_filter(self) -> str: ...  # type: ignore[empty-body]
    def _make_rec(self, rule: DevRecommendationRule, *, start_date: date, end_date: date, **kwargs: Any) -> dict[str, Any]: ...  # type: ignore[empty-body]

    async def _detect_session_cost_spike(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-C01: A session cost more than 3× the 7-day median."""
        rule = rule_map.get("DR-P0-C01")
        if not rule:
            return []

        multiplier = rule.threshold_config.get("spike_multiplier", 3.0)
        min_sessions = rule.threshold_config.get("min_sessions", 5)

        query = """
        SELECT
            tool_name,
            session_id,
            sumMerge(total_cost_cents) AS session_cost,
            medianMerge(total_cost_cents) OVER (PARTITION BY tool_name) AS median_cost,
            minMerge(session_start) AS started_at
        FROM dev_session_summary
        WHERE workspace_id = {workspace_id:UInt32}
          AND minMerge(session_start) >= {start_date:Date}
        GROUP BY workspace_id, tool_name, session_id
        HAVING session_cost > {multiplier:Float64} * median_cost
           AND median_cost > 0
        ORDER BY session_cost DESC
        LIMIT 5
        """
        # Simplified version without window function (ClickHouse AggMT limitation):
        query = """
        WITH session_stats AS (
            SELECT
                tool_name,
                session_id,
                sumMerge(total_cost_cents) AS session_cost,
                minMerge(session_start)    AS started_at
            FROM dev_session_summary
            WHERE workspace_id = {workspace_id:UInt32}
              AND minMerge(session_start) >= {start_date:Date}
            GROUP BY workspace_id, tool_name, session_id
        ),
        tool_median AS (
            SELECT tool_name, median(session_cost) AS med_cost
            FROM session_stats
            GROUP BY tool_name
            HAVING count() >= {min_sessions:UInt32}
        )
        SELECT s.tool_name, s.session_id, s.session_cost, t.med_cost, s.started_at
        FROM session_stats s
        JOIN tool_median t ON s.tool_name = t.tool_name
        WHERE s.session_cost > {multiplier:Float64} * t.med_cost
        ORDER BY s.session_cost DESC
        LIMIT 3
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_sessions": min_sessions,
                "multiplier": multiplier,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, session_id, session_cost, med_cost, started_at = row
            spike_x = round(session_cost / med_cost, 1) if med_cost > 0 else 0
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "session_id": session_id,
                "title": rule.title,
                "description": f"Session on {started_at} cost {spike_x}× your median session cost for {tool_name}.",
                "severity": "high",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": f"Review this {tool_name} session",
                "evidence": {
                    "session_id": session_id,
                    "session_cost_cents": session_cost,
                    "median_cost_cents": med_cost,
                    "spike_multiplier": spike_x,
                    "tool_name": tool_name,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_cache_write_waste(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-C02: High cache writes, low cache reads."""
        rule = rule_map.get("DR-P0-C02")
        if not rule:
            return []

        query = """
        SELECT
            tool_name,
            sum(cache_write_tokens)  AS total_write,
            sum(cache_read_tokens)   AS total_read,
            sum(prompt_tokens)       AS total_input
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
        GROUP BY tool_name
        HAVING total_input > 10000
           AND (total_write / total_input) > 0.6
           AND total_read / greatest(total_write, 1) < 0.2
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, total_write, total_read, total_input = row
            write_pct = round(100 * total_write / max(total_input, 1), 1)
            read_rate = round(100 * total_read / max(total_write, 1), 1)
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"{write_pct}% of your {tool_name} tokens are cache writes, "
                    f"but only {read_rate}% of those writes are ever read back. "
                    "Your prompt prefix may be changing too frequently to benefit from caching."
                ),
                "severity": "high",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Stabilise your system prompt to unlock cache reuse",
                "evidence": {
                    "tool_name": tool_name,
                    "cache_write_tokens": total_write,
                    "cache_read_tokens": total_read,
                    "cache_write_pct": write_pct,
                    "cache_read_rate_pct": read_rate,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_context_accumulation_no_cache(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-C03: Context grows monotonically but cache reads are near zero."""
        rule = rule_map.get("DR-P0-C03")
        if not rule:
            return []

        query = """
        SELECT tool_name,
               count() AS sessions,
               avg(maxMerge(peak_context_tokens)) AS avg_peak_context,
               avg(sumMerge(total_cache_read_tokens) /
                   greatest(sumMerge(total_input_tokens), 1)) AS avg_cache_read_ratio
        FROM dev_session_summary
        WHERE workspace_id = {workspace_id:UInt32}
          AND minMerge(session_start) >= {start_date:Date}
        GROUP BY workspace_id, tool_name
        HAVING sessions >= {min_sessions:UInt32}
           AND avg_peak_context > 20000
           AND avg_cache_read_ratio < 0.05
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_sessions": MIN_SESSIONS_FOR_RULES,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, sessions, avg_peak, avg_cache_ratio = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"Your {tool_name} sessions average {int(avg_peak):,} peak context tokens "
                    f"but cache reads are {round(avg_cache_ratio * 100, 1)}% of input tokens. "
                    "Enabling prompt caching on stable context could reduce costs by up to 90%."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Enable prompt caching for large contexts",
                "evidence": {
                    "tool_name": tool_name,
                    "sessions_analysed": sessions,
                    "avg_peak_context_tokens": int(avg_peak),
                    "avg_cache_read_ratio_pct": round(avg_cache_ratio * 100, 1),
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_plan_overprovisioned(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-C04: Max20 plan but concurrent sessions rarely exceed 3."""
        rule = rule_map.get("DR-P0-C04")
        if not rule:
            return []

        # Check if any sessions on this workspace use max20 plan
        query = """
        SELECT count(DISTINCT session_id) AS session_count,
               max(session_turn_number)    AS max_turns
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND plan_type = 'max20'
          AND toDate(timestamp) >= {start_date:Date}
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
            })
            rows = result.result_rows
            if not rows or rows[0][0] < MIN_SESSIONS_FOR_RULES:
                return []
        except Exception:
            return []

        # Simplified: if total sessions is low, surface the recommendation
        session_count = rows[0][0]
        if session_count < 20:  # proxy for low usage
            return [{
                "rule_id": rule.id,
                "tool_name": "claude_code",
                "title": rule.title,
                "description": (
                    f"You have {session_count} sessions on a Max20 plan over the past 30 days. "
                    "If you rarely run more than 5 concurrent sessions, Max5 ($100/mo less) may be sufficient."
                ),
                "severity": "low",
                "estimated_savings_cents_monthly": 10000,  # $100/mo estimated
                "estimated_savings_label": "~$100/month by downgrading to Max5",
                "evidence": {
                    "plan_type": "max20",
                    "session_count": session_count,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            }]
        return []


    async def _detect_quota_burn_rate(
        self,
        workspace_id: int,
        start_date: date,  # noqa: ARG002
        end_date: date,  # noqa: ARG002
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-Q01: On track to exhaust quota before month ends."""
        rule = rule_map.get("DR-P0-Q01")
        if not rule:
            return []

        today = date.today()
        month_start = today.replace(day=1)
        days_elapsed = (today - month_start).days + 1
        days_in_month = 30  # approximation
        days_remaining = days_in_month - days_elapsed

        if days_remaining < rule.threshold_config.get("days_remaining_threshold", 7):
            return []  # Too close to end of month to be actionable

        query = """
        SELECT tool_name,
               sum(total_cost_cents) AS spend_so_far
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND billing_mode = 'api_key'
          AND toDate(timestamp) >= {month_start:Date}
          AND toDate(timestamp) <= {today:Date}
        GROUP BY tool_name
        HAVING spend_so_far > 0
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "month_start": month_start,
                "today": today,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, spend_so_far = row
            daily_rate = spend_so_far / max(days_elapsed, 1)
            projected_month = daily_rate * days_in_month
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"At your current burn rate of ${daily_rate/100:.2f}/day, "
                    f"your estimated {tool_name} API spend this month will be "
                    f"${projected_month/100:.2f}."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Monitor daily spend",
                "evidence": {
                    "tool_name": tool_name,
                    "spend_so_far_cents": spend_so_far,
                    "days_elapsed": days_elapsed,
                    "daily_rate_cents": round(daily_rate, 2),
                    "projected_month_cents": round(projected_month, 2),
                },
                "period_start": datetime.combine(month_start, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(today, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_daily_velocity_spike(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-Q02: Today's spend is 2× the 30-day daily average."""
        rule = rule_map.get("DR-P0-Q02")
        if not rule:
            return []

        multiplier = rule.threshold_config.get("spike_multiplier", 2.0)
        today = date.today()

        query = """
        SELECT
            toDate(timestamp) AS day,
            sum(total_cost_cents) AS daily_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
        GROUP BY day
        ORDER BY day
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
        except Exception:
            return []

        rows = result.result_rows
        if len(rows) < 7:
            return []

        daily_costs = {r[0]: r[1] for r in rows}
        avg_cost = sum(daily_costs.values()) / len(daily_costs)
        today_cost = daily_costs.get(today, 0)

        if today_cost > multiplier * avg_cost and avg_cost > 0:
            return [{
                "rule_id": rule.id,
                "tool_name": "",
                "title": rule.title,
                "description": (
                    f"Today's AI tool spend (${today_cost/100:.2f}) is "
                    f"{round(today_cost/avg_cost, 1)}× your 30-day daily average (${avg_cost/100:.2f}). "
                    "One session may have been unusually expensive."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Review today's sessions",
                "evidence": {
                    "today_cost_cents": today_cost,
                    "avg_daily_cost_cents": round(avg_cost, 2),
                    "spike_multiplier": round(today_cost / avg_cost, 1),
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            }]
        return []


    async def _detect_quota_rate_limit_hits(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-Q05: HTTP 429 errors in daemon sessions."""
        rule = rule_map.get("DR-P0-Q05")
        if not rule:
            return []

        min_count = rule.threshold_config.get("min_429_count", 3)

        query = """
        SELECT tool_name, count() AS error_count
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND status = 429
          AND toDate(timestamp) >= {start_date:Date}
        GROUP BY tool_name
        HAVING error_count >= {min_count:UInt32}
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_count": min_count,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, error_count = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"{error_count} rate-limit (429) errors were recorded for {tool_name} "
                    f"in the past {(end_date - start_date).days} days. "
                    "Consider spreading sessions across time or upgrading your plan."
                ),
                "severity": "high",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Reduce 429s to avoid failed sessions",
                "evidence": {"tool_name": tool_name, "error_count_429": error_count},
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_session_abandonment(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-Q08: More than 30% of sessions end with <3 turns and no files written."""
        rule = rule_map.get("DR-P0-Q08")
        if not rule:
            return []

        max_turns = rule.threshold_config.get("max_turns", 3)
        min_abandonment_rate = rule.threshold_config.get("min_abandonment_rate", 0.30)

        query = """
        SELECT
            tool_name,
            count() AS total_sessions,
            countIf(turns <= {max_turns:UInt32} AND files_written_count = 0) AS abandoned
        FROM (
            SELECT
                tool_name,
                session_id,
                countMerge(total_turns)              AS turns,
                length(groupUniqArrayMerge(all_files_written)) AS files_written_count
            FROM dev_session_summary
            WHERE workspace_id = {workspace_id:UInt32}
              AND minMerge(session_start) >= {start_date:Date}
            GROUP BY workspace_id, tool_name, session_id
        )
        GROUP BY tool_name
        HAVING total_sessions >= {min_sessions:UInt32}
           AND (abandoned / total_sessions) >= {min_rate:Float64}
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "max_turns": max_turns,
                "min_sessions": MIN_SESSIONS_FOR_RULES,
                "min_rate": min_abandonment_rate,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, total, abandoned = row
            rate = round(100 * abandoned / max(total, 1), 1)
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"{rate}% of your {tool_name} sessions ({abandoned}/{total}) end with "
                    f"fewer than {max_turns} turns and no files written. "
                    "These planning sessions cost credits without producing output."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": f"Reduce abandoned sessions (~{abandoned} this period)",
                "evidence": {
                    "tool_name": tool_name,
                    "total_sessions": total,
                    "abandoned_sessions": abandoned,
                    "abandonment_rate_pct": rate,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_session_restart_loop(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-S01: Multiple short sessions started within 5 minutes of each other."""
        rule = rule_map.get("DR-P0-S01")
        if not rule:
            return []

        gap_minutes = rule.threshold_config.get("gap_minutes", 5)

        query = """
        SELECT tool_name, count() AS rapid_restarts
        FROM (
            SELECT
                tool_name,
                session_id,
                minMerge(session_start) AS started_at,
                lagInFrame(minMerge(session_start)) OVER (
                    PARTITION BY workspace_id, tool_name
                    ORDER BY minMerge(session_start)
                ) AS prev_start
            FROM dev_session_summary
            WHERE workspace_id = {workspace_id:UInt32}
              AND minMerge(session_start) >= {start_date:Date}
            GROUP BY workspace_id, tool_name, session_id
        )
        WHERE dateDiff('minute', prev_start, started_at) <= {gap_minutes:UInt32}
        GROUP BY tool_name
        HAVING rapid_restarts >= {min_occurrences:UInt32}
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "gap_minutes": gap_minutes,
                "min_occurrences": rule.threshold_config.get("min_occurrences", 3),
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, count = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"{count} times in this period you started a new {tool_name} session "
                    f"within {gap_minutes} minutes of ending another. "
                    "Each restart rebuilds context from scratch and costs credits. "
                    "Use /resume or continue the existing session instead."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Continue existing sessions instead of restarting",
                "evidence": {"tool_name": tool_name, "rapid_restart_count": count},
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_frequent_context_resets(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-S02: Context tokens drop to near-zero multiple times mid-session."""
        rule = rule_map.get("DR-P0-S02")
        if not rule:
            return []

        query = """
        SELECT tool_name, count() AS sessions_with_resets
        FROM (
            SELECT
                tool_name,
                session_id,
                countIf(context_tokens_at_turn < 1000 AND session_turn_number > 3) AS reset_events
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND source = 'daemon'
              AND toDate(timestamp) >= {start_date:Date}
            GROUP BY tool_name, session_id
            HAVING reset_events >= {min_resets:UInt32}
        )
        GROUP BY tool_name
        HAVING sessions_with_resets >= 2
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_resets": rule.threshold_config.get("min_resets", 3),
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, count = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"In {count} {tool_name} sessions, context drops to near-zero mid-session. "
                    "Over-use of /compact or /clear discards the cache prefix you paid to build."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Use /compact less aggressively",
                "evidence": {"tool_name": tool_name, "sessions_with_resets": count},
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_high_files_read_low_output(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-Q07: Files-read count grows while completion tokens shrink."""
        rule = rule_map.get("DR-P0-Q07")
        if not rule:
            return []

        query = """
        SELECT
            tool_name,
            avg(length(arrayFilter(x -> x != '', files_read)))   AS avg_files_per_turn,
            avg(completion_tokens)                                AS avg_completion_tokens,
            count(DISTINCT session_id)                           AS sessions
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND toDate(timestamp) >= {start_date:Date}
        GROUP BY tool_name
        HAVING sessions >= {min_sessions:UInt32}
           AND avg_files_per_turn > 5
           AND avg_completion_tokens < 200
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_sessions": MIN_SESSIONS_FOR_RULES,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, avg_files, avg_completion, sessions = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"Your {tool_name} turns average {round(avg_files, 1)} files read "
                    f"but only {round(avg_completion)} completion tokens. "
                    "Loading more files than Claude uses effectively wastes context budget."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Reduce file context loading",
                "evidence": {
                    "tool_name": tool_name,
                    "avg_files_per_turn": round(avg_files, 1),
                    "avg_completion_tokens": round(avg_completion),
                    "sessions_analysed": sessions,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_same_files_across_sessions(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-S07: Same files appear in files_read across 3+ sessions."""
        rule = rule_map.get("DR-P0-S07")
        if not rule:
            return []

        min_sessions = rule.threshold_config.get("min_sessions_with_file", 3)

        query = """
        SELECT tool_name, file, count(DISTINCT session_id) AS session_count
        FROM (
            SELECT tool_name, session_id, arrayJoin(files_read) AS file
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND source = 'daemon'
              AND toDate(timestamp) >= {start_date:Date}
              AND length(files_read) > 0
        )
        WHERE file != ''
        GROUP BY tool_name, file
        HAVING session_count >= {min_sessions:UInt32}
        ORDER BY session_count DESC
        LIMIT 5
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_sessions": min_sessions,
            })
        except Exception:
            return []

        if not result.result_rows:
            return []

        top_files = [(r[0], r[1], r[2]) for r in result.result_rows]
        tool_name = top_files[0][0]
        return [{
            "rule_id": rule.id,
            "tool_name": tool_name,
            "title": rule.title,
            "description": (
                f"Files like '{top_files[0][1]}' appear in {top_files[0][2]} different sessions. "
                "These are prime candidates for a persistent project-level system prompt or CLAUDE.md."
            ),
            "severity": "low",
            "estimated_savings_cents_monthly": 0,
            "estimated_savings_label": "Use persistent context for frequently-read files",
            "evidence": {"top_repeated_files": [
                {"file": f, "session_count": c} for _, f, c in top_files
            ]},
            "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
            "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
        }]


    async def _detect_prompt_cache_miss_after_write(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-CA01: Cache written but subsequent turns don't read from it."""
        rule = rule_map.get("DR-P0-CA01")
        if not rule:
            return []

        query = """
        SELECT tool_name,
               count(DISTINCT session_id)          AS sessions,
               avg(cache_write_tokens)             AS avg_write,
               avg(cache_read_tokens)              AS avg_read
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND toDate(timestamp) >= {start_date:Date}
          AND cache_write_tokens >= {min_write:UInt32}
        GROUP BY tool_name
        HAVING sessions >= {min_sessions:UInt32}
           AND avg_read / greatest(avg_write, 1) < 0.05
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_write": rule.threshold_config.get("min_cache_write_tokens", 1000),
                "min_sessions": MIN_SESSIONS_FOR_RULES,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, sessions, avg_write, avg_read = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"Across {sessions} {tool_name} sessions, cache writes average "
                    f"{int(avg_write):,} tokens but cache reads are only "
                    f"{round(100 * avg_read / max(avg_write, 1), 1)}% of that. "
                    "Your prompt prefix may be changing between turns, preventing cache reuse."
                ),
                "severity": "high",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Stabilise system prompt to enable cache reads",
                "evidence": {
                    "tool_name": tool_name,
                    "sessions_analysed": sessions,
                    "avg_cache_write_tokens": int(avg_write),
                    "avg_cache_read_tokens": int(avg_read),
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_cache_expiry_churn(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-CA02: High cache writes followed by gaps >1h causing cache expiry."""
        rule = rule_map.get("DR-P0-CA02")
        if not rule:
            return []

        expiry_minutes = rule.threshold_config.get("cache_expiry_minutes", 60)

        query = """
        SELECT tool_name, count() AS expiry_events
        FROM (
            SELECT
                tool_name,
                session_id,
                minMerge(session_start)              AS started_at,
                maxMerge(session_end)                AS ended_at,
                sumMerge(total_cache_write_tokens)   AS cache_writes,
                lagInFrame(maxMerge(session_end)) OVER (
                    PARTITION BY workspace_id, tool_name
                    ORDER BY minMerge(session_start)
                ) AS prev_ended_at
            FROM dev_session_summary
            WHERE workspace_id = {workspace_id:UInt32}
              AND minMerge(session_start) >= {start_date:Date}
            GROUP BY workspace_id, tool_name, session_id
            HAVING cache_writes >= {min_write:UInt32}
        )
        WHERE dateDiff('minute', prev_ended_at, started_at) > {expiry_minutes:UInt32}
          AND prev_ended_at IS NOT NULL
        GROUP BY tool_name
        HAVING expiry_events >= 3
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_write": rule.threshold_config.get("min_cache_write_tokens", 2000),
                "expiry_minutes": expiry_minutes,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, count = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"In {count} cases, a {tool_name} session with significant cache writes "
                    f"was followed by a gap of over {expiry_minutes} minutes before the next session. "
                    "Anthropic caches expire after ~1 hour, so this cache value was lost."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Start follow-up sessions within the cache window",
                "evidence": {"tool_name": tool_name, "cache_expiry_events": count},
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_large_context_no_cache(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-CA03: Context >50k tokens per turn but zero cache reads."""
        rule = rule_map.get("DR-P0-CA03")
        if not rule:
            return []

        min_ctx = rule.threshold_config.get("min_context_tokens", 50000)

        query = """
        SELECT tool_name, count() AS turns, avg(context_tokens_at_turn) AS avg_ctx
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND toDate(timestamp) >= {start_date:Date}
          AND context_tokens_at_turn >= {min_ctx:UInt32}
          AND cache_read_tokens < 100
        GROUP BY tool_name
        HAVING turns >= 10
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_ctx": min_ctx,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, turns, avg_ctx = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"{turns} {tool_name} turns had contexts averaging {int(avg_ctx):,} tokens "
                    "without any cache reads. Enabling prompt caching on large contexts "
                    "can reduce costs by up to 90% for repeated content."
                ),
                "severity": "high",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Enable prompt caching — large contexts qualify",
                "evidence": {
                    "tool_name": tool_name,
                    "turns_with_large_context": turns,
                    "avg_context_tokens": int(avg_ctx),
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_cache_prefix_too_short(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-P0-CA05: Cache write tokens < 30% of input tokens."""
        rule = rule_map.get("DR-P0-CA05")
        if not rule:
            return []

        min_ratio = rule.threshold_config.get("min_cache_prefix_ratio", 0.30)

        query = """
        SELECT tool_name,
               avg(cache_write_tokens / greatest(prompt_tokens, 1)) AS avg_prefix_ratio,
               count() AS turns
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND source = 'daemon'
          AND toDate(timestamp) >= {start_date:Date}
          AND cache_write_tokens > 0
          AND prompt_tokens > 10000
        GROUP BY tool_name
        HAVING turns >= 10
           AND avg_prefix_ratio < {min_ratio:Float64}
        """
        try:
            result = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "min_ratio": min_ratio,
            })
        except Exception:
            return []

        recommendations = []
        for row in result.result_rows:
            tool_name, avg_ratio, turns = row
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": tool_name,
                "title": rule.title,
                "description": (
                    f"Your {tool_name} cache prefix covers only {round(avg_ratio * 100, 1)}% "
                    "of your prompt tokens. A longer, more stable prefix would cache more "
                    "of your context and reduce costs on repeated turns."
                ),
                "severity": "low",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": "Extend cache prefix for better coverage",
                "evidence": {
                    "tool_name": tool_name,
                    "avg_cache_prefix_pct": round(avg_ratio * 100, 1),
                    "turns_analysed": turns,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        return recommendations


    async def _detect_api_vs_subscription_crossover(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """C05: Developer is spending more on API than a subscription would cost."""
        rule = rule_map.get("DR-P0-C05")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    sum(total_cost_cents) / 100.0 AS total_cost_usd,
                    count(DISTINCT session_id) AS sessions
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                  AND billing_mode = 'api_key'
                GROUP BY tool_name
                HAVING total_cost_usd > 20
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, total_cost_usd, sessions = row
                monthly_proj = float(total_cost_usd) * (30 / max((end_date - start_date).days, 1))
                if monthly_proj < 20:
                    continue
                savings = max(0, int((monthly_proj - 20) * 100))
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"Your projected monthly API spend on {tool_name} is "
                        f"${monthly_proj:.0f}. A Claude Max subscription (~$20/mo) "
                        "may be more cost-effective at your usage level."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": savings,
                    "estimated_savings_label": f"Switch to subscription and save ~${savings // 100}/mo",
                    "evidence": {
                        "tool_name": tool_name,
                        "period_cost_usd": round(float(total_cost_usd), 2),
                        "projected_monthly_usd": round(monthly_proj, 2),
                        "sessions": sessions,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("C05 detection failed: %s", exc)
        return recommendations


    async def _detect_tool_redundancy(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """C06: Developer uses multiple tools that overlap in capability."""
        rule = rule_map.get("DR-P0-C06")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    groupUniqArray(tool_name) AS tools,
                    sum(total_cost_cents) / 100.0 AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY workspace_id
                HAVING length(tools) >= 2 AND total_cost > 5
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tools, total_cost = row
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tools[0] if tools else "",
                    "title": rule.title,
                    "description": (
                        f"You used {len(tools)} AI coding tools ({', '.join(tools)}) this period. "
                        "Consolidating to one primary tool reduces context-switching and may lower costs."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(float(total_cost) * 15),
                    "estimated_savings_label": "Consolidate tools to reduce redundant spend",
                    "evidence": {
                        "tools_used": list(tools),
                        "period_cost_usd": round(float(total_cost), 2),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("C06 detection failed: %s", exc)
        return recommendations


    async def _detect_session_sprawl(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """C07: Developer starts many sessions but each has very few turns."""
        rule = rule_map.get("DR-P0-C07")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    count(DISTINCT session_id) AS total_sessions,
                    avg(turns) AS avg_turns
                FROM (
                    SELECT tool_name, session_id, count() AS turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                      AND session_id != ''
                    GROUP BY tool_name, session_id
                ) sub
                GROUP BY tool_name
                HAVING avg_turns < 3 AND total_sessions >= 10
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, total_sessions, avg_turns = row
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"You started {total_sessions} {tool_name} sessions averaging only "
                        f"{round(float(avg_turns), 1)} turns each. Continuing existing sessions "
                        "instead of restarting avoids re-uploading context on every new session."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Reduce context reload costs by reusing sessions",
                    "evidence": {
                        "tool_name": tool_name,
                        "total_sessions": total_sessions,
                        "avg_turns_per_session": round(float(avg_turns), 1),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("C07 detection failed: %s", exc)
        return recommendations


    async def _detect_off_hours_batch_opportunity(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """C08: Large context operations during peak hours that could run off-peak."""
        rule = rule_map.get("DR-P0-C08")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    countIf(toHour(timestamp) BETWEEN 9 AND 17) AS peak_turns,
                    countIf(toHour(timestamp) NOT BETWEEN 9 AND 17) AS offpeak_turns,
                    avgIf(input_tokens, toHour(timestamp) BETWEEN 9 AND 17) AS avg_peak_ctx
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY tool_name
                HAVING peak_turns > 50 AND avg_peak_ctx > 50000
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, peak_turns, offpeak_turns, avg_peak_ctx = row
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"You run large context {tool_name} sessions ({int(avg_peak_ctx):,} avg tokens) "
                        "mostly during business hours. Scheduling long analysis tasks during off-peak "
                        "hours can reduce rate-limit interruptions and improve throughput."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Shift batch workloads off-peak for better throughput",
                    "evidence": {
                        "tool_name": tool_name,
                        "peak_turns": peak_turns,
                        "offpeak_turns": offpeak_turns,
                        "avg_peak_context_tokens": int(avg_peak_ctx),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("C08 detection failed: %s", exc)
        return recommendations


    async def _detect_weekend_burn(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """Q03: Significant token spend on weekends; may indicate unattended runs."""
        rule = rule_map.get("DR-P0-Q03")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    sumIf(total_cost_cents / 100.0, toDayOfWeek(timestamp) IN (6, 7)) AS weekend_cost,
                    sum(total_cost_cents) / 100.0 AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY tool_name
                HAVING total_cost > 0 AND (weekend_cost / total_cost) > 0.4
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, weekend_cost, total_cost = row
                pct = round(float(weekend_cost) / max(float(total_cost), 0.01) * 100, 1)
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"{pct}% of your {tool_name} spend occurs on weekends. "
                        "If these are unattended or automated runs, verify they're intentional "
                        "and not runaway processes consuming quota."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(float(weekend_cost) * 100 * 2),
                    "estimated_savings_label": f"Review weekend usage ({pct}% of spend)",
                    "evidence": {
                        "tool_name": tool_name,
                        "weekend_cost_usd": round(float(weekend_cost), 4),
                        "total_cost_usd": round(float(total_cost), 4),
                        "weekend_pct": pct,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("Q03 detection failed: %s", exc)
        return recommendations


    async def _detect_max20_headroom(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """Q04: Developer on Max20 plan approaching or exceeding 5x quota."""
        rule = rule_map.get("DR-P0-Q04")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    count() AS total_turns,
                    sum(total_cost_cents) / 100.0 AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND plan_type = 'max_20'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY tool_name
                HAVING total_cost > 80
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, total_turns, total_cost = row
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"Your {tool_name} usage (${float(total_cost):.2f} this period) "
                        "suggests you may be approaching or exceeding your Max20 5x usage limit. "
                        "Consider upgrading to Max5 plan for heavier workloads."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Upgrade plan to avoid quota throttling",
                    "evidence": {
                        "tool_name": tool_name,
                        "total_turns": total_turns,
                        "period_cost_usd": round(float(total_cost), 2),
                        "plan_type": "max_20",
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("Q04 detection failed: %s", exc)
        return recommendations


    async def _detect_context_window_inefficiency(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """Q06: Input tokens consistently near context limit, causing truncation risk."""
        rule = rule_map.get("DR-P0-Q06")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    avg(input_tokens) AS avg_input,
                    max(input_tokens) AS max_input,
                    countIf(input_tokens > 150000) AS near_limit_turns,
                    count() AS total_turns
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY tool_name
                HAVING avg_input > 100000 AND near_limit_turns > 5
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, avg_input, max_input, near_limit_turns, total_turns = row
                pct = round(near_limit_turns / max(total_turns, 1) * 100, 1)
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"{pct}% of your {tool_name} turns use >150K input tokens. "
                        "Working near the context limit risks truncation and wastes tokens "
                        "on stale context. Use /compact or start focused sub-sessions."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Use /compact to trim stale context",
                    "evidence": {
                        "tool_name": tool_name,
                        "avg_input_tokens": int(avg_input),
                        "max_input_tokens": int(max_input),
                        "near_limit_turns": near_limit_turns,
                        "near_limit_pct": pct,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("Q06 detection failed: %s", exc)
        return recommendations


    async def _detect_peak_hour_concentration(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """S03: Usage heavily concentrated in a narrow peak window causing rate limits."""
        rule = rule_map.get("DR-P0-S03")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    toHour(timestamp) AS hour_of_day,
                    count() AS turns
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY tool_name, hour_of_day
                ORDER BY tool_name, turns DESC
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            from collections import defaultdict
            tool_hours: dict[str, list] = defaultdict(list)
            for row in rows.result_rows:
                tool_name, hour, turns = row
                tool_hours[tool_name].append((hour, turns))

            for tool_name, hour_data in tool_hours.items():
                total = sum(t for _, t in hour_data)
                if total < 30:
                    continue
                top_hour_turns = hour_data[0][1] if hour_data else 0
                top_pct = top_hour_turns / max(total, 1) * 100
                if top_pct < 40:
                    continue
                top_hour = hour_data[0][0]
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"{round(top_pct, 1)}% of your {tool_name} usage occurs in hour {top_hour:02d}:00 UTC. "
                        "Spreading usage throughout the day reduces rate-limit risk and improves response latency."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Spread usage to avoid rate limit spikes",
                    "evidence": {
                        "tool_name": tool_name,
                        "peak_hour_utc": top_hour,
                        "peak_hour_pct": round(top_pct, 1),
                        "total_turns": total,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("S03 detection failed: %s", exc)
        return recommendations


    async def _detect_single_tool_dependency(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """S04: Developer relies 100% on a single AI tool - no fallback configured."""
        rule = rule_map.get("DR-P0-S04")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    groupUniqArray(tool_name) AS tools,
                    count() AS total_turns
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY workspace_id
                HAVING length(tools) = 1 AND total_turns >= 50
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tools, total_turns = row
                tool_name = tools[0] if tools else ""
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"All {total_turns} of your AI coding turns used {tool_name}. "
                        "Consider configuring a secondary tool or provider as a fallback "
                        "for when your primary tool is unavailable or rate-limited."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Configure a secondary AI tool for resilience",
                    "evidence": {
                        "tool_name": tool_name,
                        "total_turns": total_turns,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("S04 detection failed: %s", exc)
        return recommendations


    async def _detect_model_upgrade_opportunity(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """S05: Developer uses expensive model for simple tasks (low output token ratio)."""
        rule = rule_map.get("DR-P0-S05")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    model,
                    avg(output_tokens) AS avg_output,
                    avg(input_tokens) AS avg_input,
                    count() AS turns,
                    sum(total_cost_cents) / 100.0 AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                  AND model LIKE '%opus%'
                GROUP BY tool_name, model
                HAVING avg_output < 200 AND avg_input < 10000 AND turns > 20
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, model, avg_output, avg_input, turns, total_cost = row
                savings_pct = 80
                savings = int(float(total_cost) * savings_pct / 100 * 100 * 3)
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"You used {model} for {turns} short tasks (avg {int(avg_output)} output tokens). "
                        "Claude Sonnet handles most coding tasks at ~80% lower cost. "
                        "Reserve Opus for complex reasoning tasks."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": savings,
                    "estimated_savings_label": f"Switch to Sonnet for short tasks, save ~{savings_pct}%",
                    "evidence": {
                        "tool_name": tool_name,
                        "model": model,
                        "avg_output_tokens": int(avg_output),
                        "avg_input_tokens": int(avg_input),
                        "turns": turns,
                        "period_cost_usd": round(float(total_cost), 4),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("S05 detection failed: %s", exc)
        return recommendations


    async def _detect_aider_edit_inefficiency(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """S06: Aider sessions with many files read but few files written (low edit rate)."""
        rule = rule_map.get("DR-P0-S06")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    session_id,
                    sum(length(files_read)) AS total_files_read,
                    sum(length(files_written)) AS total_files_written,
                    count() AS turns,
                    sum(total_cost_cents) / 100.0 AS session_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND tool_name = 'aider'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                  AND session_id != ''
                GROUP BY session_id
                HAVING total_files_read > 10
                   AND (total_files_written = 0 OR total_files_read / total_files_written > 5)
                   AND session_cost > 0.01
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            if not rows:
                return []
            total_waste_cost = sum(float(r[4]) for r in rows)
            recommendations.append({
                "rule_id": rule.id,
                "tool_name": "aider",
                "title": rule.title,
                "description": (
                    f"{len(rows)} Aider sessions read many files but made few or no edits. "
                    "Add only the files you intend to edit to Aider's context with `/add` "
                    "to avoid loading read-only context into the expensive context window."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": int(total_waste_cost * 100 * 3),
                "estimated_savings_label": "Use /add selectively to reduce context waste",
                "evidence": {
                    "tool_name": "aider",
                    "wasteful_sessions": len(rows),
                    "period_waste_cost_usd": round(total_waste_cost, 4),
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        except Exception as exc:
            logger.warning("S06 detection failed: %s", exc)
        return recommendations


    async def _detect_cache_thrash(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """CA04: Cache writes are not followed by cache reads (cache written then discarded)."""
        rule = rule_map.get("DR-P0-CA04")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    sum(cache_write_tokens) AS total_writes,
                    sum(cache_read_tokens) AS total_reads,
                    sum(total_cost_cents) / 100.0 AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY tool_name
                HAVING total_writes > 100000 AND total_reads < total_writes * 0.3
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, total_writes, total_reads, _total_cost = row
                ratio = round(int(total_reads) / max(int(total_writes), 1) * 100, 1)
                waste_est = int(int(total_writes) * 0.0000025 * 100 * 3)
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"Your {tool_name} cache is being written but rarely read "
                        f"({ratio}% read-back rate). Cache writes cost extra; if the "
                        "cache expires before reuse, you pay the write premium with no benefit. "
                        "Keep sessions alive longer to reuse cached context."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": waste_est,
                    "estimated_savings_label": "Reuse cached context by maintaining session continuity",
                    "evidence": {
                        "tool_name": tool_name,
                        "cache_write_tokens": int(total_writes),
                        "cache_read_tokens": int(total_reads),
                        "cache_read_back_pct": ratio,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CA04 detection failed: %s", exc)
        return recommendations


    async def _detect_tool_specific_cache_advice(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict,
    ) -> list[dict]:
        """CA06: Tool-specific cache configuration advice based on usage patterns."""
        rule = rule_map.get("DR-P0-CA06")
        if not rule:
            return []
        recommendations: list[dict] = []
        try:
            query = """
                SELECT
                    tool_name,
                    count(DISTINCT session_id) AS sessions,
                    avg(cache_write_tokens) AS avg_cache_write,
                    avg(input_tokens) AS avg_input,
                    sum(total_cost_cents) / 100.0 AS total_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
                GROUP BY tool_name
                HAVING total_cost > 1 AND avg_cache_write < 1000 AND avg_input > 20000
            """
            rows = execute_query(query, {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            })
            for row in rows.result_rows:
                tool_name, sessions, avg_cache_write, avg_input, total_cost = row
                tip = {
                    "claude_code": "Enable prompt caching in Claude Code settings or use CLAUDE.md to cache project context.",
                    "aider": "Use `--cache-prompts` flag to enable Aider's built-in prompt caching.",
                    "codex": "Codex caches automatically; ensure sessions are long enough for cache warm-up.",
                }.get(tool_name, "Enable prompt caching in your tool's configuration.")
                recommendations.append({
                    "rule_id": rule.id,
                    "tool_name": tool_name,
                    "title": rule.title,
                    "description": (
                        f"Your {tool_name} sessions average {int(avg_input):,} input tokens "
                        f"but only {int(avg_cache_write):,} cache write tokens. {tip}"
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(float(total_cost) * 30 * 100),
                    "estimated_savings_label": "Enable caching to reduce repeated context costs",
                    "evidence": {
                        "tool_name": tool_name,
                        "sessions": sessions,
                        "avg_input_tokens": int(avg_input),
                        "avg_cache_write_tokens": int(avg_cache_write),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CA06 detection failed: %s", exc)
        return recommendations

    # ==========================================================================
    # Step-4 Rule Implementations
    # ==========================================================================
    # Naming: _detect_<category-prefix>_<short-name>
    # Categories: cm (context management), fa (file analysis),
    #             pt (peak/timing), ba (billing/account)
    # ==========================================================================

    # ── Context Management ─────────────────────────────────────────────────────

