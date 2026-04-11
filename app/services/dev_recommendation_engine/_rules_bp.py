"""Behavioral Pattern rules — P3 monthly (DR-BP-01..07)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _BPRulesMixin:
    """Behavioral Pattern detection rules (DR-BP-01..07) — monthly, 30-day lookback."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_bp_end_of_day_burnout(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BP-01 (monthly): Afternoon sessions 25%+ more expensive than morning sessions."""
        rule = rule_map.get("DR-BP-01")
        if not rule:
            return []
        afternoon_worse_pct = rule.threshold_config.get("afternoon_worse_pct", 25)
        min_sessions_per_bucket = rule.threshold_config.get("min_sessions_per_bucket", 5)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT toHour(timestamp) AS hour_utc,
                       avg(total_cost_cents) AS avg_cost,
                       count(DISTINCT session_id) AS sessions
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                GROUP BY hour_utc
                HAVING sessions >= {min_sessions:UInt32}
                ORDER BY hour_utc
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "min_sessions": min_sessions_per_bucket,
                },
            )
            hour_data: dict[int, float] = {}
            for row in rows.result_rows:
                hour_utc, avg_cost = int(row[0]), float(row[1] or 0)
                hour_data[hour_utc] = avg_cost

            # Compare morning (UTC 5–11 = typical 9am-3pm in UTC+4..UTC-6) vs
            # afternoon (UTC 14–20 = typical 6pm-midnight same range)
            morning_hours = [hour_data[h] for h in range(5, 12) if h in hour_data]
            afternoon_hours = [hour_data[h] for h in range(14, 21) if h in hour_data]

            if not morning_hours or not afternoon_hours:
                return recs

            morning_avg = sum(morning_hours) / len(morning_hours)
            afternoon_avg = sum(afternoon_hours) / len(afternoon_hours)

            if morning_avg < 1 or afternoon_avg < morning_avg * (1 + afternoon_worse_pct / 100):
                return recs

            pct_worse = int((afternoon_avg - morning_avg) / morning_avg * 100)
            recs.append({
                "rule_id": rule.id, "tool_name": "",
                "title": rule.title,
                "description": (
                    f"Your afternoon sessions cost {pct_worse}% more than morning sessions on average "
                    f"({afternoon_avg:.1f}¢ vs {morning_avg:.1f}¢ per request). Fatigue leads to "
                    f"vaguer prompts, more retries, and longer context chains. "
                    f"Schedule complex agentic work in the morning and save reviews for afternoon."
                ),
                "severity": "low",
                "estimated_savings_cents_monthly": int((afternoon_avg - morning_avg) * len(afternoon_hours) * 20),
                "estimated_savings_label": "Schedule complex tasks in morning when prompt quality is higher",
                "evidence": {
                    "morning_avg_cost_cents": round(morning_avg, 2),
                    "afternoon_avg_cost_cents": round(afternoon_avg, 2),
                    "pct_worse": pct_worse,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        except Exception as exc:
            logger.warning("BP-01 detection failed: %s", exc)
        return recs

    async def _detect_bp_monday_reorientation(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BP-02 (monthly): Monday sessions have significantly higher startup tokens than other weekdays."""
        rule = rule_map.get("DR-BP-02")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT toDayOfWeek(timestamp) AS dow,
                       avg(startup_tokens) AS avg_startup,
                       count() AS sessions
                FROM (
                    SELECT session_id,
                           min(timestamp) AS ts,
                           anyIf(prompt_tokens, turn_number = 1) AS startup_tokens
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                )
                GROUP BY toDayOfWeek(ts) AS dow
                HAVING sessions >= 3
                ORDER BY dow
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            dow_data: dict[int, tuple[float, int]] = {}
            for row in rows.result_rows:
                dow, avg_startup, sessions = int(row[0]), float(row[1] or 0), int(row[2] or 0)
                dow_data[dow] = (avg_startup, sessions)

            # dow=1 is Monday in ClickHouse toDayOfWeek
            monday = dow_data.get(1)
            if not monday:
                return recs

            other_days = [v[0] for k, v in dow_data.items() if k != 1 and v[1] >= 3]
            if not other_days:
                return recs

            other_avg = sum(other_days) / len(other_days)
            monday_avg = monday[0]

            if monday_avg < other_avg * 1.4:  # Less than 40% worse — not significant
                return recs

            pct_worse = int((monday_avg - other_avg) / other_avg * 100)
            recs.append({
                "rule_id": rule.id, "tool_name": "",
                "title": rule.title,
                "description": (
                    f"Monday sessions average {monday_avg:.0f} startup tokens vs "
                    f"{other_avg:.0f} on other weekdays ({pct_worse}% more). "
                    f"This is a Monday reorientation pattern — you're re-explaining project "
                    f"context from scratch each week. Keep a session-end summary doc and "
                    f"load it at Monday's first session to skip the reorientation."
                ),
                "severity": "low",
                "estimated_savings_cents_monthly": int((monday_avg - other_avg) * monday[1] * 0.001 * 4),
                "estimated_savings_label": "Create a weekly context-handoff note to avoid Monday reorientation",
                "evidence": {
                    "monday_avg_startup_tokens": int(monday_avg),
                    "other_days_avg_startup_tokens": int(other_avg),
                    "pct_worse": pct_worse,
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        except Exception as exc:
            logger.warning("BP-02 detection failed: %s", exc)
        return recs

    async def _detect_bp_context_reset_after_meeting(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BP-03 (monthly): Sessions starting 25–90 min after previous end with heavy startup — post-meeting reset."""
        rule = rule_map.get("DR-BP-03")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS post_meeting_restarts
                FROM (
                    WITH sessions AS (
                        SELECT session_id,
                               min(timestamp) AS started_at,
                               max(timestamp) AS ended_at,
                               anyIf(prompt_tokens, turn_number = 1) AS startup_tokens
                        FROM llm_requests
                        WHERE workspace_id = {workspace_id:UInt32}
                          AND source = 'daemon'
                          AND toDate(timestamp) >= {start_date:Date}
                        GROUP BY session_id
                    )
                    SELECT s2.session_id
                    FROM sessions s1
                    JOIN sessions s2 ON (
                        dateDiff('minute', s1.ended_at, s2.started_at) BETWEEN 25 AND 90
                        AND s1.session_id != s2.session_id
                    )
                    WHERE s2.startup_tokens > 8000
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                post_meeting_restarts = int(row[0] or 0)
                if post_meeting_restarts < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{post_meeting_restarts} sessions started with very high context loads "
                        f"25–90 minutes after a previous session ended — a post-meeting context "
                        f"reset pattern. Meetings break flow; rebuilding context afterwards is "
                        f"expensive. Before meetings, ask Claude to write a brief status snapshot. "
                        f"Load it when you resume to skip the re-explanation."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": post_meeting_restarts * 15,
                    "estimated_savings_label": "Create pre-meeting context snapshots to resume quickly",
                    "evidence": {"post_meeting_restarts": post_meeting_restarts},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("BP-03 detection failed: %s", exc)
        return recs

    async def _detect_bp_time_of_day_model(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BP-04 (monthly): Expensive models used at all hours including low-complexity off-peak work."""
        rule = rule_map.get("DR-BP-04")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    countIf(toHour(timestamp) >= 22 OR toHour(timestamp) < 6) AS offpeak_requests,
                    avgIf(total_cost_cents, toHour(timestamp) >= 22 OR toHour(timestamp) < 6) AS offpeak_avg_cost,
                    avgIf(total_cost_cents, toHour(timestamp) >= 8 AND toHour(timestamp) < 18) AS peak_avg_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND lower(model) LIKE '%opus%'
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                offpeak_requests = int(row[0] or 0)
                offpeak_avg_cost = float(row[1] or 0)
                peak_avg_cost = float(row[2] or 0)
                if offpeak_requests < 10:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{offpeak_requests} Opus requests ran during off-peak hours (night/early morning) "
                        f"at {offpeak_avg_cost:.1f}¢ avg cost. Late-night or early-morning work tends "
                        f"to be lower-stakes — documentation, summaries, simple refactors. "
                        f"Switch to Sonnet or Haiku for off-peak work; save Opus for peak-hour "
                        f"complex reasoning sessions."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int(offpeak_requests * offpeak_avg_cost * 0.5 * 4 / 100),
                    "estimated_savings_label": "Downgrade to Sonnet/Haiku for off-peak lower-stakes work",
                    "evidence": {
                        "offpeak_opus_requests": offpeak_requests,
                        "offpeak_avg_cost_cents": round(offpeak_avg_cost, 2),
                        "peak_avg_cost_cents": round(peak_avg_cost, 2),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("BP-04 detection failed: %s", exc)
        return recs

    async def _detect_bp_weekend_work_pattern(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BP-05 (monthly): Weekend sessions significantly longer/more expensive than weekday sessions."""
        rule = rule_map.get("DR-BP-05")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    avgIf(session_cost, is_weekend) AS weekend_avg_cost,
                    avgIf(session_cost, NOT is_weekend) AS weekday_avg_cost,
                    countIf(is_weekend) AS weekend_sessions
                FROM (
                    SELECT session_id,
                           sum(total_cost_cents) AS session_cost,
                           toDayOfWeek(min(timestamp)) IN (6, 7) AS is_weekend
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                )
                HAVING weekend_sessions >= 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                weekend_avg = float(row[0] or 0)
                weekday_avg = float(row[1] or 0)
                weekend_sessions = int(row[2] or 0)
                if weekend_sessions < 5 or weekday_avg < 1:
                    continue
                ratio = weekend_avg / weekday_avg if weekday_avg > 0 else 0
                if ratio < 1.5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Weekend sessions cost {ratio:.1f}x more than weekday sessions "
                        f"({weekend_avg:.1f}¢ vs {weekday_avg:.1f}¢ avg). "
                        f"Weekend work without teammates to review often leads to longer, "
                        f"more exploratory sessions with Claude. Consider batching weekend work "
                        f"into shorter, more focused sessions with explicit goals."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": int((weekend_avg - weekday_avg) * weekend_sessions * 0.3),
                    "estimated_savings_label": "Scope weekend sessions with explicit goals to reduce exploratory overhead",
                    "evidence": {
                        "weekend_avg_cost_cents": round(weekend_avg, 2),
                        "weekday_avg_cost_cents": round(weekday_avg, 2),
                        "cost_ratio": round(ratio, 2),
                        "weekend_sessions": weekend_sessions,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("BP-05 detection failed: %s", exc)
        return recs

    async def _detect_bp_session_duration_sweet_spot(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BP-06 (monthly): Find the session duration bucket with best cost-per-output ratio."""
        rule = rule_map.get("DR-BP-06")
        if not rule:
            return []
        min_sessions_per_bucket = rule.threshold_config.get("min_sessions_per_bucket", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    intDiv(dur_min, 10) * 10 AS duration_bucket,
                    count() AS sessions,
                    avg(cost_per_output_token) AS avg_efficiency
                FROM (
                    SELECT session_id,
                           dateDiff('minute', min(timestamp), max(timestamp)) AS dur_min,
                           sum(total_cost_cents) AS cost,
                           sum(completion_tokens) AS output_tokens,
                           cost / nullIf(output_tokens, 0) AS cost_per_output_token
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING dur_min > 0 AND output_tokens > 100
                )
                GROUP BY duration_bucket
                HAVING sessions >= {min_sessions:UInt32}
                ORDER BY avg_efficiency ASC
                LIMIT 10
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "min_sessions": min_sessions_per_bucket,
                },
            )
            buckets = []
            for row in rows.result_rows:
                bucket, sessions, efficiency = int(row[0] or 0), int(row[1] or 0), float(row[2] or 0)
                buckets.append({"bucket": bucket, "sessions": sessions, "efficiency": efficiency})

            if len(buckets) < 2:
                return recs

            # Best bucket is lowest cost per output token
            best = buckets[0]
            worst = buckets[-1]
            if worst["efficiency"] < best["efficiency"] * 1.5:
                return recs

            recs.append({
                "rule_id": rule.id, "tool_name": "",
                "title": rule.title,
                "description": (
                    f"Your most efficient sessions are {best['bucket']}–{best['bucket'] + 10} minutes long "
                    f"(lowest cost-per-output-token). Sessions in the {worst['bucket']}+ minute range "
                    f"are {worst['efficiency'] / best['efficiency']:.1f}x less efficient — context "
                    f"accumulates faster than useful output. Target {best['bucket']}–{best['bucket'] + 10} "
                    f"minute sessions with clear exit criteria."
                ),
                "severity": "low",
                "estimated_savings_cents_monthly": 0,
                "estimated_savings_label": f"Target {best['bucket']}–{best['bucket'] + 10} min sessions for peak efficiency",
                "evidence": {
                    "optimal_duration_bucket_minutes": best["bucket"],
                    "worst_duration_bucket_minutes": worst["bucket"],
                    "efficiency_ratio": round(worst["efficiency"] / best["efficiency"], 2),
                    "buckets": buckets[:5],
                },
                "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
            })
        except Exception as exc:
            logger.warning("BP-06 detection failed: %s", exc)
        return recs

    async def _detect_bp_prompt_length_quality(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BP-07 (monthly): Correlate first-turn prompt length with session efficiency."""
        rule = rule_map.get("DR-BP-07")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    avgIf(efficiency, first_tokens < 200) AS short_efficiency,
                    avgIf(efficiency, first_tokens BETWEEN 200 AND 800) AS medium_efficiency,
                    avgIf(efficiency, first_tokens > 800) AS long_efficiency,
                    countIf(first_tokens < 200) AS short_sessions,
                    countIf(first_tokens BETWEEN 200 AND 800) AS medium_sessions,
                    countIf(first_tokens > 800) AS long_sessions
                FROM (
                    SELECT session_id,
                           anyIf(prompt_tokens, turn_number = 1) AS first_tokens,
                           sum(completion_tokens) / nullIf(count(), 0) AS efficiency
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING first_tokens > 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                short_eff = float(row[0] or 0)
                medium_eff = float(row[1] or 0)
                long_eff = float(row[2] or 0)
                short_sessions = int(row[3] or 0)
                medium_sessions = int(row[4] or 0)

                if short_sessions < 5 or medium_sessions < 5:
                    continue

                # Find which bucket produces best output per turn
                best_label, best_eff = "medium (200–800 token)", medium_eff
                if long_eff > best_eff * 1.2:
                    best_label, best_eff = "detailed (800+ token)", long_eff
                elif short_eff > medium_eff and short_eff > long_eff:
                    best_label, best_eff = "short (<200 token)", short_eff

                worst_eff = min(short_eff, medium_eff, long_eff) if all([short_eff, medium_eff, long_eff]) else 0
                if worst_eff < 1 or best_eff < worst_eff * 1.3:
                    continue

                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Sessions started with {best_label} first prompts produce the most output "
                        f"per turn ({best_eff:.0f} avg completion tokens). Short openers (<200 tokens) "
                        f"produce {short_eff:.0f} tokens/turn, medium 200–800 produce {medium_eff:.0f}, "
                        f"and detailed 800+ produce {long_eff:.0f}. "
                        f"Match your opening prompt length to what actually works for your workflow."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": f"Use {best_label} openers for highest output quality",
                    "evidence": {
                        "short_prompt_avg_output_per_turn": round(short_eff, 1),
                        "medium_prompt_avg_output_per_turn": round(medium_eff, 1),
                        "long_prompt_avg_output_per_turn": round(long_eff, 1),
                        "optimal_bucket": best_label,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("BP-07 detection failed: %s", exc)
        return recs
