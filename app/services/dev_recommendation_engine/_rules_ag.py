"""Agent / Multi-Agent rules — P1 nightly (DR-AG-01..05)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _AGRulesMixin:
    """Agent / Multi-Agent detection rules (DR-AG-01..05)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    # ------------------------------------------------------------------
    # DR-AG-01 — Rule 27: Runaway Agent Loop
    # ------------------------------------------------------------------

    async def _detect_ag_runaway_loop(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-AG-01 (nightly): Session > 50 turns OR > 10K tokens/min — likely runaway loop."""
        rule = rule_map.get("DR-AG-01")
        if not rule:
            return []
        max_turns = rule.threshold_config.get("max_turns", 50)
        max_tpm = rule.threshold_config.get("max_tokens_per_min", 10000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT session_id,
                       count() AS turns,
                       sum(total_tokens) AS tokens,
                       dateDiff('minute', min(timestamp), max(timestamp)) AS dur_min,
                       tokens / nullIf(dur_min, 0) AS tokens_per_min,
                       anyLast(tool_name) AS tool_name
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                GROUP BY session_id
                HAVING turns > {max_turns:UInt32} OR tokens_per_min > {max_tpm:UInt32}
                ORDER BY tokens DESC
                LIMIT 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "max_turns": max_turns, "max_tpm": max_tpm},
            )
            for row in rows.result_rows:
                sid, turns, tokens, dur_min, tpm, tool = (
                    str(row[0]), int(row[1]), int(row[2]), int(row[3] or 1),
                    float(row[4] or 0), str(row[5] or "")
                )
                recs.append({
                    "rule_id": rule.id, "tool_name": tool, "session_id": sid,
                    "title": rule.title,
                    "description": (
                        f"Possible runaway agent loop: {turns} turns over {dur_min} minutes, "
                        f"{tokens // 1000}K tokens total "
                        f"({int(tpm // 1000)}K tokens/min). "
                        f"Use --max-turns 10 and --timeout-minutes 30 to cap automated sessions."
                    ),
                    "severity": "high",
                    "estimated_savings_cents_monthly": int(tokens * 0.00015),
                    "estimated_savings_label": "A 10-turn cap would have limited this session's cost",
                    "evidence": {
                        "session_id": sid, "turn_count": turns, "total_tokens": tokens,
                        "duration_minutes": dur_min, "tokens_per_minute": int(tpm),
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("AG-01 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-AG-02 — Rule 28: Subagent Model Mismatch
    # ------------------------------------------------------------------

    async def _detect_ag_subagent_model_mismatch(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-AG-02 (nightly): 5+ short Sonnet turns per session — subagent work on expensive model."""
        rule = rule_map.get("DR-AG-02")
        if not rule:
            return []
        min_short_turns = rule.threshold_config.get("min_short_turns", 5)
        max_tokens_per_turn = rule.threshold_config.get("max_tokens_per_turn", 3000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count(DISTINCT session_id) AS affected_sessions,
                       count() AS total_short_turns
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND lower(model) LIKE '%sonnet%'
                  AND total_tokens < {max_tpt:UInt32}
                HAVING affected_sessions > 0
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "max_tpt": max_tokens_per_turn},
            )
            for row in rows.result_rows:
                sessions, short_turns = int(row[0] or 0), int(row[1] or 0)
                if sessions < 2 or short_turns // max(sessions, 1) < min_short_turns:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{short_turns} short Sonnet turns (<{max_tokens_per_turn // 1000}K tokens each) "
                        f"across {sessions} sessions — likely subagent exploration tasks. "
                        f"Haiku handles most subagent work at 90% lower cost. "
                        f"Specify the model when spawning subagents: "
                        f"\"Use a haiku subagent to investigate the auth module\"."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(short_turns * 3),
                    "estimated_savings_label": "Switching subagent work to Haiku saves ~90% on those turns",
                    "evidence": {
                        "affected_sessions": sessions,
                        "short_sonnet_turns": short_turns,
                        "tokens_per_turn_threshold": max_tokens_per_turn,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("AG-02 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-AG-03 — Rule 29: Idle Teammates
    # ------------------------------------------------------------------

    async def _detect_ag_idle_teammates(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-AG-03 (nightly): Sessions with 15+ minute gaps mid-session and 10+ turns."""
        rule = rule_map.get("DR-AG-03")
        if not rule:
            return []
        max_gap_min = rule.threshold_config.get("max_gap_minutes", 15)
        min_turns = rule.threshold_config.get("min_turns", 10)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS idle_sessions,
                       avg(max_gap_min) AS avg_gap
                FROM (
                    SELECT session_id,
                           max(dateDiff('minute',
                               lagInFrame(timestamp, 1, timestamp) OVER (
                                   PARTITION BY session_id ORDER BY turn_number),
                               timestamp)) AS max_gap_min,
                           count() AS total_turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING max_gap_min > {max_gap:UInt32} AND total_turns > {min_turns:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "max_gap": max_gap_min, "min_turns": min_turns},
            )
            for row in rows.result_rows:
                idle_sessions, avg_gap = int(row[0] or 0), float(row[1] or 0)
                if idle_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{idle_sessions} sessions had teammate agents idle for "
                        f"{avg_gap:.0f}+ minutes mid-session this week. "
                        f"Active agent teammates maintain their context window even when idle. "
                        f"Clean up agent teams when their task is done — don't leave teammates "
                        f"running while you step away."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": idle_sessions * 15,
                    "estimated_savings_label": "Dismiss idle teammates to stop context window consumption",
                    "evidence": {
                        "idle_sessions": idle_sessions,
                        "avg_idle_gap_minutes": round(avg_gap, 1),
                        "gap_threshold_minutes": max_gap_min,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("AG-03 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-AG-04 — Rule 70: Agent Team Oversize
    # ------------------------------------------------------------------

    async def _detect_ag_team_oversize(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-AG-04 (nightly): Sessions with abnormally high per-turn token cost — large agent team."""
        rule = rule_map.get("DR-AG-04")
        if not rule:
            return []
        min_tokens_per_turn = rule.threshold_config.get("min_tokens_per_turn", 15000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS heavy_sessions,
                       avg(tpt) AS avg_tokens_per_turn
                FROM (
                    SELECT session_id,
                           sum(total_tokens) / nullIf(count(), 0) AS tpt
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING tpt > {min_tpt:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_tpt": min_tokens_per_turn},
            )
            for row in rows.result_rows:
                heavy_sessions, avg_tpt = int(row[0] or 0), int(row[1] or 0)
                if heavy_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{heavy_sessions} sessions had ~{avg_tpt // 1000}K tokens per turn "
                        f"(typical: ~5K). This often indicates multiple agent teammates running "
                        f"in parallel — a 3-agent team uses ~7x more tokens than a single agent. "
                        f"Keep teams to 2-3 agents max and use Sonnet (not Opus) for teammates."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(heavy_sessions * avg_tpt * 0.00015 * 0.5),
                    "estimated_savings_label": "Limit agent team size to 2-3 to reduce parallel token consumption",
                    "evidence": {
                        "high_cost_sessions": heavy_sessions,
                        "avg_tokens_per_turn": avg_tpt,
                        "threshold_tokens_per_turn": min_tokens_per_turn,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("AG-04 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-AG-05 — Rule 71: Parallel Instances Without Worktrees
    # ------------------------------------------------------------------

    async def _detect_ag_parallel_no_worktrees(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-AG-05 (nightly): Multiple concurrent sessions on the same project."""
        rule = rule_map.get("DR-AG-05")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS collision_slots,
                       max(concurrent) AS max_concurrent,
                       count(DISTINCT toDate(slot)) AS collision_days
                FROM (
                    SELECT project_hash, toStartOfFiveMinutes(timestamp) AS slot,
                           uniqExact(session_id) AS concurrent
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND project_hash != ''
                    GROUP BY project_hash, slot
                    HAVING concurrent >= 2
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                collision_slots, max_concurrent, collision_days = (
                    int(row[0] or 0), int(row[1] or 0), int(row[2] or 0)
                )
                if collision_slots < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Up to {max_concurrent} Claude Code sessions ran simultaneously "
                        f"on the same project on {collision_days} days this week. "
                        f"Without Git worktrees, parallel sessions on the same repo cause "
                        f"merge conflicts → expensive rework. "
                        f"Use: git worktree add ../feature-branch feature-branch"
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": collision_days * 30,
                    "estimated_savings_label": "Use git worktrees to enable conflict-free parallel agent sessions",
                    "evidence": {
                        "collision_time_slots": collision_slots,
                        "max_concurrent_sessions": max_concurrent,
                        "days_with_collisions": collision_days,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("AG-05 detection failed: %s", exc)
        return recs
