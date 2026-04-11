"""Weekly digest service — builds and stores per-developer weekly summaries.

Queries ClickHouse dev_session_summary for usage data, fetches active
dev recommendations, and upserts a WeeklyDigest row for the given week.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clickhouse import execute_query
from app.models.dev_recommendation import DevRecommendation
from app.models.weekly_digest import WeeklyDigest
from app.schemas.developer import DevDigestResponse

logger = logging.getLogger(__name__)


class WeeklyDigestService:
    """Builds and persists weekly developer digests."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def generate_and_store(
        self,
        workspace_id: int,
        user_id: int,
        week_start: date | None = None,
    ) -> WeeklyDigest:
        """Generate the weekly digest for a developer and upsert to DB.

        Args:
            workspace_id: Workspace identifier.
            user_id: User identifier.
            week_start: Monday of the target week (defaults to last Monday).

        Returns:
            Persisted WeeklyDigest ORM instance.
        """
        if week_start is None:
            today = datetime.now(UTC).date()
            week_start = today - timedelta(days=today.weekday())  # Monday

        week_end = week_start + timedelta(days=6)  # Sunday

        # Pull session stats from ClickHouse
        session_stats = self._fetch_session_stats(workspace_id, week_start, week_end)
        tool_breakdown = self._fetch_tool_breakdown(workspace_id, week_start, week_end)
        model_breakdown = self._fetch_model_breakdown(workspace_id, week_start, week_end)

        # Fetch top 5 active dev recommendations
        top_recs = await self._fetch_top_recommendations(workspace_id, user_id)

        # Estimate quota status (best-effort from session stats)
        quota_status = self._estimate_quota_status(session_stats, tool_breakdown)

        # WoW change: compare to previous week
        prev_week_start = week_start - timedelta(days=7)
        prev_week_end = prev_week_start + timedelta(days=6)
        prev_stats = self._fetch_session_stats(workspace_id, prev_week_start, prev_week_end)
        wow_pct = self._calc_wow_change(
            float(session_stats.get("total_cost_usd", 0)),
            float(prev_stats.get("total_cost_usd", 0)),
        )

        digest_data: dict[str, Any] = {
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "generated_at": datetime.now(UTC).isoformat(),
            "top_files_read": self._fetch_top_files(workspace_id, week_start, week_end, "read"),
            "top_files_written": self._fetch_top_files(workspace_id, week_start, week_end, "written"),
        }

        # Upsert digest row
        digest = await self._upsert_digest(
            workspace_id=workspace_id,
            user_id=user_id,
            week_start=week_start,
            week_end=week_end,
            total_sessions=int(session_stats.get("total_sessions", 0)),
            total_turns=int(session_stats.get("total_turns", 0)),
            total_tokens=int(session_stats.get("total_tokens", 0)),
            total_cost_usd=Decimal(str(session_stats.get("total_cost_usd", 0))),
            tool_breakdown=tool_breakdown,
            model_breakdown=model_breakdown,
            top_recommendations=top_recs,
            quota_status=quota_status,
            wow_change_pct=wow_pct,
            digest_data=digest_data,
        )
        return digest

    # ------------------------------------------------------------------
    # ClickHouse helpers
    # ------------------------------------------------------------------

    def _fetch_session_stats(
        self,
        workspace_id: int,
        week_start: date,
        week_end: date,
    ) -> dict[str, Any]:
        """Aggregate totals for the given week from llm_requests."""
        try:
            q = """
                SELECT
                    uniqExact(session_id)                  AS total_sessions,
                    count()                                AS total_turns,
                    sum(total_tokens)                      AS total_tokens,
                    round(sum(total_cost_cents) / 100, 4)  AS total_cost_usd
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source IN ('daemon', 'api_poll')
                  AND session_id != ''
                  AND toDate(timestamp) BETWEEN {week_start:String} AND {week_end:String}
            """
            result = execute_query(
                q,
                {
                    "workspace_id": workspace_id,
                    "week_start": week_start.isoformat(),
                    "week_end": week_end.isoformat(),
                },
            )
            rows = result.result_rows
            if rows:
                cols = ["total_sessions", "total_turns", "total_tokens", "total_cost_usd"]
                return dict(zip(cols, rows[0]))
        except Exception:
            logger.exception("Failed to fetch session stats from ClickHouse")
        return {}

    def _fetch_tool_breakdown(
        self,
        workspace_id: int,
        week_start: date,
        week_end: date,
    ) -> list[dict[str, Any]]:
        """Break down cost/tokens by tool_name."""
        try:
            q = """
                SELECT
                    tool_name,
                    uniqExact(session_id)                  AS sessions,
                    sum(total_tokens)                      AS tokens,
                    round(sum(total_cost_cents) / 100, 4)  AS cost_usd
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source IN ('daemon', 'api_poll')
                  AND session_id != ''
                  AND toDate(timestamp) BETWEEN {week_start:String} AND {week_end:String}
                GROUP BY tool_name
                ORDER BY cost_usd DESC
            """
            result = execute_query(
                q,
                {
                    "workspace_id": workspace_id,
                    "week_start": week_start.isoformat(),
                    "week_end": week_end.isoformat(),
                },
            )
            out = []
            for row in result.result_rows:
                out.append({
                    "tool_name": row[0],
                    "sessions": int(row[1]),
                    "tokens": int(row[2]),
                    "cost_usd": float(row[3]),
                })
            return out
        except Exception:
            logger.exception("Failed to fetch tool breakdown")
            return []

    def _fetch_model_breakdown(
        self,
        workspace_id: int,
        week_start: date,
        week_end: date,
    ) -> list[dict[str, Any]]:
        """Break down cost/tokens by model."""
        try:
            q = """
                SELECT
                    model,
                    count()                                AS turns,
                    sum(total_tokens)                      AS tokens,
                    round(sum(total_cost_cents) / 100, 4)  AS cost_usd
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source IN ('daemon', 'api_poll')
                  AND session_id != ''
                  AND toDate(timestamp) BETWEEN {week_start:String} AND {week_end:String}
                GROUP BY model
                ORDER BY cost_usd DESC
                LIMIT 10
            """
            result = execute_query(
                q,
                {
                    "workspace_id": workspace_id,
                    "week_start": week_start.isoformat(),
                    "week_end": week_end.isoformat(),
                },
            )
            out = []
            for row in result.result_rows:
                out.append({
                    "model": row[0],
                    "turns": int(row[1]),
                    "tokens": int(row[2]),
                    "cost_usd": float(row[3]),
                })
            return out
        except Exception:
            logger.exception("Failed to fetch model breakdown")
            return []

    def _fetch_top_files(
        self,
        workspace_id: int,
        week_start: date,
        week_end: date,
        direction: str,  # "read" or "written"
    ) -> list[str]:
        """Return top 10 most-accessed file paths (read or written)."""
        col = "files_read" if direction == "read" else "files_written"
        try:
            q = f"""
                SELECT arrayJoin({col}) AS fp, count() AS n
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source IN ('daemon', 'api_poll')
                  AND toDate(timestamp) BETWEEN {{week_start:String}} AND {{week_end:String}}
                  AND length({col}) > 0
                GROUP BY fp
                ORDER BY n DESC
                LIMIT 10
            """
            result = execute_query(
                q,
                {
                    "workspace_id": workspace_id,
                    "week_start": week_start.isoformat(),
                    "week_end": week_end.isoformat(),
                },
            )
            return [row[0] for row in result.result_rows]
        except Exception:
            logger.exception("Failed to fetch top files (%s)", direction)
            return []

    # ------------------------------------------------------------------
    # PostgreSQL helpers
    # ------------------------------------------------------------------

    async def _fetch_top_recommendations(
        self,
        workspace_id: int,
        user_id: int,
    ) -> list[dict[str, Any]]:
        """Return up to 5 active dev recommendations as serialisable dicts."""
        result = await self.db.execute(
            select(DevRecommendation)
            .where(
                DevRecommendation.workspace_id == workspace_id,
                DevRecommendation.user_id == user_id,
                DevRecommendation.status == "active",
            )
            .order_by(DevRecommendation.estimated_savings_cents_monthly.desc())
            .limit(5)
        )
        recs = result.scalars().all()
        out = []
        for r in recs:
            out.append({
                "id": r.id,
                "rule_code": r.rule_code,
                "title": r.title,
                "severity": r.severity,
                "estimated_savings_cents_monthly": r.estimated_savings_cents_monthly,
            })
        return out

    async def _upsert_digest(
        self,
        workspace_id: int,
        user_id: int,
        week_start: date,
        week_end: date,
        **fields: Any,
    ) -> WeeklyDigest:
        """Insert or update the WeeklyDigest row for this (workspace, user, week)."""
        existing = await self.db.execute(
            select(WeeklyDigest).where(
                WeeklyDigest.workspace_id == workspace_id,
                WeeklyDigest.user_id == user_id,
                WeeklyDigest.week_start == week_start,
            )
        )
        digest = existing.scalar_one_or_none()

        if digest is None:
            digest = WeeklyDigest(
                workspace_id=workspace_id,
                user_id=user_id,
                week_start=week_start,
                week_end=week_end,
                **fields,
            )
            self.db.add(digest)
        else:
            digest.week_end = week_end
            for k, v in fields.items():
                setattr(digest, k, v)

        await self.db.flush()
        await self.db.refresh(digest)
        return digest

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _estimate_quota_status(
        session_stats: dict[str, Any],
        tool_breakdown: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Simple quota status summary (extended when billing integration is ready)."""
        return {
            "total_cost_usd_this_week": float(session_stats.get("total_cost_usd", 0)),
            "tool_costs": [
                {"tool_name": t["tool_name"], "cost_usd": t["cost_usd"]}
                for t in tool_breakdown
            ],
        }

    @staticmethod
    def _calc_wow_change(this_week: float, last_week: float) -> Decimal | None:
        """Return week-over-week percentage change or None if prior week is zero."""
        if last_week == 0:
            return None
        pct = ((this_week - last_week) / last_week) * 100
        return Decimal(str(round(pct, 2)))

    async def get_latest_digest(
        self,
        workspace_id: int,
        user_id: int,
    ) -> WeeklyDigest | None:
        """Return the most recent weekly digest for a developer."""
        result = await self.db.execute(
            select(WeeklyDigest)
            .where(
                WeeklyDigest.workspace_id == workspace_id,
                WeeklyDigest.user_id == user_id,
            )
            .order_by(WeeklyDigest.week_start.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()
