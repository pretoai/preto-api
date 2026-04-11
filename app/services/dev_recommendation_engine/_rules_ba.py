"""Billing and account detection methods for DevRecommendationEngine."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any, TYPE_CHECKING

from sqlalchemy import func, select
from app.models.developer_profile import DeveloperProfile
from app.models.preto_api_key import PretoAPIKey
from app.models.workspace_member import WorkspaceMember

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)



class _BARulesMixin:
    """Multi-account and billing detection rules (DR-BA-01 to DR-BA-08)."""

    db: AsyncSession  # set by DevRecommendationEngine.__init__
    _active_session_ids: list[str]  # set by DevRecommendationEngine.__init__

    # Provided by _HelpersMixin — declared here for type checker awareness
    def _session_id_filter(self) -> str: ...  # type: ignore[empty-body]
    def _make_rec(self, rule: DevRecommendationRule, *, start_date: date, end_date: date, **kwargs: Any) -> dict[str, Any]: ...  # type: ignore[empty-body]

    async def _detect_ba_api_key_override(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-01 (session-end): Declared subscription plan but events show API billing."""
        rule = rule_map.get("DR-BA-01")
        if not rule:
            return []
        threshold_pct = rule.threshold_config.get("api_billing_event_pct", 80)
        declared_plans = rule.threshold_config.get("declared_plans", ["pro", "max5", "max20"])
        recs: list[dict[str, Any]] = []
        try:
            from app.models.developer_profile import DeveloperProfile
            profile_result = await self.db.execute(
                select(DeveloperProfile).where(DeveloperProfile.workspace_id == workspace_id)
            )
            profile = profile_result.scalar_one_or_none()
            if not profile or not profile.plan_types:
                return []

            declared_subscription = any(
                plan.lower() in declared_plans
                for plan in profile.plan_types.values()
            )
            if not declared_subscription:
                return []

            sf = self._session_id_filter()
            rows = execute_query(
                f"""
                SELECT
                    countIf(billing_mode = 'api_key') AS api_events,
                    count() AS total_events
                FROM llm_requests
                WHERE workspace_id = {{workspace_id:UInt32}}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {{start_date:Date}}
                  {sf}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                api_ev, total_ev = row
                if int(total_ev) == 0:
                    continue
                api_pct = int(api_ev) / int(total_ev) * 100
                if api_pct >= threshold_pct:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"{api_pct:.0f}% of recent sessions used API key billing despite "
                            f"your declared subscription plan. ANTHROPIC_API_KEY in your "
                            f"environment overrides your subscription. "
                            f"Check: echo $ANTHROPIC_API_KEY — if it prints, remove it from ~/.zshrc."
                        ),
                        "severity": "high",
                        "estimated_savings_cents_monthly": 2000,
                        "estimated_savings_label": "API billing on top of subscription could cost $50-200+/mo extra",
                        "evidence": {"api_billing_pct": round(api_pct, 1),
                                     "api_events": int(api_ev), "total_events": int(total_ev)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("BA-01 detection failed: %s", exc)
        return recs


    async def _detect_ba_stale_api_key(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-02 (nightly): 95%+ of sessions all billing at API rates over 7 days."""
        rule = rule_map.get("DR-BA-02")
        if not rule:
            return []
        api_pct_threshold = rule.threshold_config.get("api_billing_pct", 95)
        recs: list[dict[str, Any]] = []
        try:
            from app.models.developer_profile import DeveloperProfile
            profile_result = await self.db.execute(
                select(DeveloperProfile).where(DeveloperProfile.workspace_id == workspace_id)
            )
            profile = profile_result.scalar_one_or_none()
            if not profile or not profile.plan_types:
                return []
            declared_plans = rule.threshold_config.get("declared_plans",
                                                        ["pro", "max5", "max20"])
            declared_subscription = any(
                plan.lower() in declared_plans
                for plan in profile.plan_types.values()
            )
            if not declared_subscription:
                return []

            rows = execute_query(
                """
                SELECT
                    countIf(billing_mode = 'api_key') AS api_events,
                    count() AS total_events
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                api_ev, total_ev = row
                if int(total_ev) < 10:
                    continue
                api_pct = int(api_ev) / int(total_ev) * 100
                if api_pct >= api_pct_threshold:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"Every session this week used API key billing (you're on a "
                            f"declared subscription). A hardcoded ANTHROPIC_API_KEY in your "
                            f"shell config is likely the cause. Remove it from ~/.zshrc or ~/.bashrc "
                            f"and restart your terminal."
                        ),
                        "severity": "high",
                        "estimated_savings_cents_monthly": 3000,
                        "estimated_savings_label": "All sessions paying API rates when subscription is unused",
                        "evidence": {"api_billing_pct": round(api_pct, 1),
                                     "total_events": int(total_ev)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("BA-02 detection failed: %s", exc)
        return recs


    async def _detect_ba_personal_key_on_work(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-03 (weekly): Multiple distinct API keys or billing modes across projects.

        Two signals are checked:
        1. Different physical API keys (api_key_id) used across projects — definitive
           evidence of key switching per directory.
        2. Different billing modes (api_key vs subscription) across projects — suggests
           a personal key is being used in a work project or vice versa.
        """
        rule = rule_map.get("DR-BA-03")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    uniqExact(api_key_id)              AS distinct_keys,
                    countIf(billing_mode = 'api_key')  AS api_projects,
                    countIf(billing_mode = 'subscription') AS sub_projects,
                    count(DISTINCT project_hash)       AS total_projects
                FROM (
                    SELECT project_hash,
                           anyLast(api_key_id)    AS api_key_id,
                           anyLast(billing_mode)  AS billing_mode
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND project_hash != ''
                    GROUP BY project_hash
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                distinct_keys, api_proj, sub_proj, total = int(row[0]), int(row[1]), int(row[2]), int(row[3])
                if total < 2:
                    continue
                # Fire if multiple physical keys OR mixed billing modes across projects
                multi_key = distinct_keys > 1
                mixed_billing = api_proj > 0 and sub_proj > 0
                if not (multi_key or mixed_billing):
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{'Multiple API keys' if multi_key else 'Mixed billing modes'} detected "
                        f"across {total} projects "
                        f"({'API key' if api_proj else ''}"
                        f"{' + ' if api_proj and sub_proj else ''}"
                        f"{'subscription' if sub_proj else ''}). "
                        f"A personal API key may be active in work directories — "
                        f"use direnv or .env files to pin the right key per project."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": api_proj * 200,
                    "estimated_savings_label": "Avoid paying API rates on work projects covered by subscription",
                    "evidence": {
                        "distinct_api_keys": distinct_keys,
                        "api_key_projects": api_proj,
                        "subscription_projects": sub_proj,
                        "total_projects": total,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("BA-03 detection failed: %s", exc)
        return recs


    async def _detect_ba_work_sub_personal(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-04 (weekly): Solo projects consuming significant team quota."""
        rule = rule_map.get("DR-BA-04")
        if not rule:
            return []
        solo_threshold = rule.threshold_config.get("solo_token_pct_threshold", 30)
        recs: list[dict[str, Any]] = []
        try:
            from sqlalchemy import func
            from app.models.workspace_member import WorkspaceMember
            count_result = await self.db.execute(
                select(func.count()).where(WorkspaceMember.workspace_id == workspace_id)
            )
            member_count = count_result.scalar_one_or_none() or 0
            if member_count < 2:
                return []  # Not a team workspace

            rows = execute_query(
                """
                SELECT
                    project_hash,
                    sum(total_tokens) AS project_tokens,
                    sum(total_tokens) / sumSUM AS pct_of_total
                FROM (
                    SELECT project_hash, total_tokens,
                           sum(total_tokens) OVER () AS sumSUM
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND project_hash != ''
                )
                GROUP BY project_hash, sumSUM
                HAVING pct_of_total > {threshold:Float32}
                ORDER BY project_tokens DESC
                LIMIT 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date,
                 "threshold": solo_threshold / 100},
            )
            for row in rows.result_rows:
                proj_hash, proj_tokens, pct = row
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Project {proj_hash[:8]}… consumed {float(pct)*100:.0f}% of your "
                        f"team workspace's quota ({int(proj_tokens):,} tokens). In a team "
                        f"workspace, usage counts against the org's shared quota. "
                        f"Use a personal API key for non-work projects."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(proj_tokens) // 200,
                    "estimated_savings_label": "Personal projects on team quota reduce credits for teammates",
                    "evidence": {"project_hash": proj_hash, "project_tokens": int(proj_tokens),
                                 "pct_of_team_total": round(float(pct) * 100, 1)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("BA-04 detection failed: %s", exc)
        return recs


    async def _detect_ba_auto_reload(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-05 (nightly): Recurring API billing spend pattern suggesting auto-reload.

        Detects consistent per-token spend across multiple weeks (not just days present),
        which is a stronger signal that the developer has auto-reload enabled and is
        accumulating API charges they may not intend.  Subscription users are excluded
        since their billing_mode would be 'subscription', not 'api_key'.
        """
        rule = rule_map.get("DR-BA-05")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    count(DISTINCT toMonday(timestamp))            AS weeks_with_api_spend,
                    sum(total_cost_cents) / 100.0                  AS total_spend_usd,
                    count(DISTINCT toDate(timestamp))              AS api_days
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND billing_mode = 'api_key'
                  AND toDate(timestamp) >= {start_date:Date}
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                weeks = int(row[0])
                total_usd = float(row[1])
                api_days = int(row[2])
                # Fire when API billing spans 2+ distinct weeks AND meaningful spend
                if weeks >= 2 and total_usd >= 1.0:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"${total_usd:.2f} in API-key billing detected across "
                            f"{weeks} weeks ({api_days} days). "
                            f"If you have a Claude subscription, auto-reload may be silently "
                            f"adding credits to your API account on top of your plan. "
                            f"Check Console → Billing → Auto-reload settings."
                        ),
                        "severity": "medium",
                        "estimated_savings_cents_monthly": int(total_usd * 100),
                        "estimated_savings_label": "Disable auto-reload if subscription covers your usage",
                        "evidence": {
                            "weeks_with_api_spend": weeks,
                            "total_spend_usd": round(total_usd, 2),
                            "api_billing_days": api_days,
                        },
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("BA-05 detection failed: %s", exc)
        return recs


    async def _detect_ba_project_env_override(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-06 (session-end): One project always API-billed, others use subscription."""
        rule = rule_map.get("DR-BA-06")
        if not rule:
            return []
        this_pct = rule.threshold_config.get("this_project_api_pct", 90)
        others_max = rule.threshold_config.get("others_api_pct_max", 10)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT
                    project_hash,
                    countIf(billing_mode = 'api_key') AS api_events,
                    count() AS total_events
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND source = 'daemon'
                  AND toDate(timestamp) >= {start_date:Date}
                  AND project_hash != ''
                GROUP BY project_hash
                HAVING total_events >= 5
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            project_data = {
                row[0]: {"api_pct": int(row[1]) / max(int(row[2]), 1) * 100, "events": int(row[2])}
                for row in rows.result_rows
            }
            if len(project_data) < 2:
                return []

            for proj_hash, data in project_data.items():
                others = [v["api_pct"] for k, v in project_data.items() if k != proj_hash]
                avg_others = sum(others) / len(others) if others else 0
                if data["api_pct"] >= this_pct and avg_others <= others_max:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "", "session_id": None,
                        "title": rule.title,
                        "description": (
                            f"Project {proj_hash[:8]}… always bills to your API key "
                            f"({data['api_pct']:.0f}% API billing) while your other projects "
                            f"use your subscription ({avg_others:.0f}% API). "
                            f"Check {proj_hash[:8]}…/.env for ANTHROPIC_API_KEY."
                        ),
                        "severity": "high",
                        "estimated_savings_cents_monthly": 800,
                        "estimated_savings_label": "Project .env override causing API charges instead of using subscription",
                        "evidence": {"project_hash": proj_hash,
                                     "project_api_billing_pct": round(data["api_pct"], 1),
                                     "other_projects_avg_api_pct": round(avg_others, 1)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("BA-06 detection failed: %s", exc)
        return recs


    async def _detect_ba_team_key_no_limits(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-07 (weekly): Workspace has team API keys without spend limits."""
        rule = rule_map.get("DR-BA-07")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            from app.models.preto_api_key import PretoAPIKey
            keys_result = await self.db.execute(
                select(PretoAPIKey).where(
                    PretoAPIKey.workspace_id == workspace_id,
                    PretoAPIKey.is_active == True,  # noqa: E712
                )
            )
            keys = keys_result.scalars().all()
            # Keys without spend_limit (field may not exist — handle gracefully)
            keys_without_limit = [
                k for k in keys
                if not getattr(k, "spend_limit_usd", None)
            ]
            if keys_without_limit and len(keys) >= 2:
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{len(keys_without_limit)} of your workspace API keys have no spend "
                        f"limit. A runaway automation could consume your entire monthly budget. "
                        f"Set workspace spend limits in Console → Workspace settings."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": 0,
                    "estimated_savings_label": "Spend limits prevent runaway automation from draining your budget",
                    "evidence": {"keys_without_limit": len(keys_without_limit),
                                 "total_keys": len(keys)},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("BA-07 detection failed: %s", exc)
        return recs


    async def _detect_ba_multiple_billing_surfaces(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-BA-08 (nightly): Daemon API billing AND proxy billing active same days."""
        rule = rule_map.get("DR-BA-08")
        if not rule:
            return []
        min_overlap = rule.threshold_config.get("min_overlap_days", 3)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count(DISTINCT day) AS overlap_days,
                       round(sumIf(day_proxy_cost, day_proxy_cost > 0) / 100, 4) AS proxy_cost_usd,
                       round(sumIf(day_daemon_cost, day_daemon_api_events > 0) / 100, 4) AS daemon_cost_usd
                FROM (
                    SELECT toDate(timestamp) AS day,
                           sumIf(total_cost_cents, source != 'daemon') AS day_proxy_cost,
                           sumIf(total_cost_cents, source = 'daemon' AND billing_mode = 'api_key') AS day_daemon_cost,
                           countIf(source != 'daemon') AS proxy_events,
                           countIf(source = 'daemon' AND billing_mode = 'api_key') AS day_daemon_api_events
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY day
                    HAVING proxy_events > 0 AND day_daemon_api_events > 0
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                overlap_days, proxy_cost, daemon_cost = row
                if int(overlap_days) >= min_overlap:
                    recs.append({
                        "rule_id": rule.id, "tool_name": "",
                        "title": rule.title,
                        "description": (
                            f"Both Claude Code (API-billed) and production proxy were active "
                            f"on {int(overlap_days)} days this week — proxy: ${float(proxy_cost):.2f}, "
                            f"daemon API: ${float(daemon_cost):.2f}. These are separate bills. "
                            f"Your subscription covers Claude Code; proxy charges are additional."
                        ),
                        "severity": "low",
                        "estimated_savings_cents_monthly": 0,
                        "estimated_savings_label": "Ensure you're aware of both billing streams",
                        "evidence": {"overlap_days": int(overlap_days),
                                     "proxy_cost_usd": float(proxy_cost),
                                     "daemon_api_cost_usd": float(daemon_cost)},
                        "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                        "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                    })
        except Exception as exc:
            logger.warning("BA-08 detection failed: %s", exc)
        return recs

