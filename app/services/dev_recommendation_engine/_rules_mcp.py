"""MCP Overhead rules — P1 nightly (DR-MCP-01..03)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _MCPRulesMixin:
    """MCP Overhead detection rules (DR-MCP-01..03)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    # ------------------------------------------------------------------
    # DR-MCP-01 — Rule 24: MCP Context Bloat
    # ------------------------------------------------------------------

    async def _detect_mcp_context_bloat(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MCP-01 (nightly): Average session startup > 15K tokens — heavy MCP overhead."""
        rule = rule_map.get("DR-MCP-01")
        if not rule:
            return []
        min_startup = rule.threshold_config.get("min_startup_tokens", 15000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT avg(startup_tokens) AS avg_startup, count() AS sessions
                FROM (
                    SELECT session_id, anyIf(prompt_tokens, turn_number = 1) AS startup_tokens
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING startup_tokens > 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                avg_startup, sessions = int(row[0] or 0), int(row[1] or 0)
                if sessions < 3 or avg_startup < min_startup:
                    continue
                savings_per_session = avg_startup - 5000  # target: ~5K startup
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Your sessions start with ~{avg_startup // 1000}K tokens of MCP overhead "
                        f"(recommended: under 5K). Each connected MCP server loads its full "
                        f"tool schema on every turn — even unused servers cost tokens. "
                        f"Run /mcp to see connected servers and disable unused ones before sessions."
                    ),
                    "severity": "high" if avg_startup > 30000 else "medium",
                    "estimated_savings_cents_monthly": int(savings_per_session * 0.00015 * sessions * 4),
                    "estimated_savings_label": f"Reducing startup from {avg_startup // 1000}K to 5K saves tokens every session",
                    "evidence": {
                        "avg_startup_tokens": avg_startup,
                        "sessions_analyzed": sessions,
                        "startup_threshold": min_startup,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MCP-01 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-MCP-02 — Rule 25: Unused MCP Servers
    # ------------------------------------------------------------------

    async def _detect_mcp_unused_servers(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MCP-02 (nightly): 5+ sessions with high startup overhead but few tool calls."""
        rule = rule_map.get("DR-MCP-02")
        if not rule:
            return []
        min_sessions = rule.threshold_config.get("min_unused_sessions", 5)
        startup_threshold = rule.threshold_config.get("startup_threshold", 10000)
        max_tool_calls = rule.threshold_config.get("max_tool_calls", 5)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS unused_sessions,
                       avg(startup_tokens) AS avg_overhead
                FROM (
                    SELECT session_id,
                           anyIf(prompt_tokens, turn_number = 1) AS startup_tokens,
                           sum(tool_calls_count) AS total_calls
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING startup_tokens > {startup_threshold:UInt32}
                       AND total_calls < {max_tool_calls:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "startup_threshold": startup_threshold, "max_tool_calls": max_tool_calls},
            )
            for row in rows.result_rows:
                unused_sessions, avg_overhead = int(row[0] or 0), int(row[1] or 0)
                if unused_sessions < min_sessions:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{unused_sessions} sessions loaded ~{avg_overhead // 1000}K tokens "
                        f"of MCP overhead but used fewer than {max_tool_calls} tool calls. "
                        f"You're paying for tool definitions that Claude never called. "
                        f"Use /mcp before each session to toggle off servers you won't need."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(avg_overhead * 0.00015 * unused_sessions * 4),
                    "estimated_savings_label": "Disable unused MCP servers to eliminate wasted startup tokens",
                    "evidence": {
                        "sessions_with_unused_mcp": unused_sessions,
                        "avg_overhead_tokens": avg_overhead,
                        "tool_call_threshold": max_tool_calls,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MCP-02 detection failed: %s", exc)
        return recs

    # ------------------------------------------------------------------
    # DR-MCP-03 — Rule 26: MCP Tool Call Overhead
    # ------------------------------------------------------------------

    async def _detect_mcp_tool_call_overhead(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-MCP-03 (nightly): Sessions with 30+ tool calls — each carries schema overhead."""
        rule = rule_map.get("DR-MCP-03")
        if not rule:
            return []
        min_calls = rule.threshold_config.get("min_tool_calls", 30)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS heavy_sessions,
                       avg(total_calls) AS avg_calls
                FROM (
                    SELECT session_id, sum(tool_calls_count) AS total_calls
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING total_calls > {min_calls:UInt32}
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date, "min_calls": min_calls},
            )
            for row in rows.result_rows:
                heavy_sessions, avg_calls = int(row[0] or 0), int(row[1] or 0)
                if heavy_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{heavy_sessions} sessions had {avg_calls}+ tool calls on average. "
                        f"Each MCP tool call carries full schema overhead. For simple operations "
                        f"(file listing, basic grep), use CLI commands directly — lower overhead "
                        f"than MCP tool calls that re-send the full schema."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": heavy_sessions * 10,
                    "estimated_savings_label": "Replace MCP tool calls with direct CLI for simple operations",
                    "evidence": {"heavy_tool_call_sessions": heavy_sessions, "avg_tool_calls": avg_calls},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("MCP-03 detection failed: %s", exc)
        return recs
