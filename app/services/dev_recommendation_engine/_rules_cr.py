"""Code Review rules — P2 weekly (DR-CR-01..04)."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from app.core.clickhouse import execute_query
from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _CRRulesMixin:
    """Code Review detection rules (DR-CR-01..04)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_cr_full_codebase_review(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CR-01 (weekly): Sessions reading 20+ files with 10:1 input:output ratio."""
        rule = rule_map.get("DR-CR-01")
        if not rule:
            return []
        min_files = rule.threshold_config.get("min_files_read", 20)
        input_output_ratio = rule.threshold_config.get("input_output_ratio", 10)
        max_output_tokens = rule.threshold_config.get("max_output_tokens", 5000)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS review_sessions,
                       sum(total_cost_cents) AS total_cost
                FROM (
                    SELECT session_id,
                           uniqExact(f) AS unique_files,
                           sum(prompt_tokens) AS total_input,
                           sum(completion_tokens) AS total_output,
                           sum(total_cost_cents) AS total_cost_cents
                    FROM llm_requests
                    ARRAY JOIN files_read AS f
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND length(files_read) > 0
                    GROUP BY session_id
                    HAVING unique_files >= {min_files:UInt32}
                      AND total_output < {max_output:UInt32}
                      AND total_input > total_output * {ratio:UInt32}
                )
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "min_files": min_files,
                    "max_output": max_output_tokens,
                    "ratio": input_output_ratio,
                },
            )
            for row in rows.result_rows:
                review_sessions, total_cost = int(row[0] or 0), int(row[1] or 0)
                if review_sessions < 2:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{review_sessions} sessions read 20+ files with very little output — "
                        f"a sign of whole-codebase code review. Full-codebase review loads "
                        f"thousands of tokens that Claude won't act on. Instead, review only "
                        f"changed files per PR by scoping with @filename or git diff output."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": total_cost * 2,
                    "estimated_savings_label": "Scope code reviews to changed files, not the whole codebase",
                    "evidence": {"review_sessions": review_sessions, "total_cost_cents": total_cost},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CR-01 detection failed: %s", exc)
        return recs

    async def _detect_cr_review_on_every_push(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CR-02 (weekly): 3+ review-pattern sessions per day across multiple days."""
        rule = rule_map.get("DR-CR-02")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS high_review_days,
                       sum(daily_cost) AS total_cost
                FROM (
                    SELECT toDate(timestamp) AS day,
                           count(DISTINCT session_id) AS review_sessions,
                           sum(total_cost_cents) AS daily_cost
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                      AND tool_calls_count > 5
                      AND completion_tokens < 500
                    GROUP BY day
                    HAVING review_sessions >= 3
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                high_review_days, total_cost = int(row[0] or 0), int(row[1] or 0)
                if high_review_days < 3:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Automated review-style sessions ran on {high_review_days} separate days "
                        f"this period — costing ${total_cost / 100:.2f} total. Running full code "
                        f"review on every push burns credits fast. Configure Claude to review only "
                        f"PRs with 50+ changed lines, or batch nightly instead of per-push."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": total_cost * 3,
                    "estimated_savings_label": "Limit automated code review to meaningful PRs (50+ lines changed)",
                    "evidence": {"high_review_days": high_review_days, "total_cost_cents": total_cost},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CR-02 detection failed: %s", exc)
        return recs

    async def _detect_cr_no_review_conventions(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CR-03 (weekly): Review sessions with very low startup tokens — no CLAUDE.md loaded."""
        rule = rule_map.get("DR-CR-03")
        if not rule:
            return []
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS no_convention_sessions
                FROM (
                    SELECT session_id,
                           anyIf(prompt_tokens, turn_number = 1) AS startup_tokens,
                           sum(tool_calls_count) AS total_calls,
                           sum(completion_tokens) AS total_output
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING startup_tokens < 500
                      AND total_calls >= 5
                      AND total_output < 1000
                )
                """,
                {"workspace_id": workspace_id, "start_date": start_date},
            )
            for row in rows.result_rows:
                no_convention_sessions = int(row[0] or 0)
                if no_convention_sessions < 5:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"{no_convention_sessions} review sessions had very low startup tokens "
                        f"— meaning no CLAUDE.md was loaded. Without review conventions defined "
                        f"in CLAUDE.md, Claude re-derives your standards each session, increasing "
                        f"token use and inconsistency. Add a `## Code Review` section to CLAUDE.md."
                    ),
                    "severity": "low",
                    "estimated_savings_cents_monthly": no_convention_sessions * 8,
                    "estimated_savings_label": "Define review conventions in CLAUDE.md to avoid re-deriving standards",
                    "evidence": {"sessions_without_conventions": no_convention_sessions},
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CR-03 detection failed: %s", exc)
        return recs

    async def _detect_cr_auto_review_no_budget(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-CR-04 (weekly): Automated review sessions with high cost and no apparent budget cap."""
        rule = rule_map.get("DR-CR-04")
        if not rule:
            return []
        min_cost_cents = rule.threshold_config.get("min_cost_cents", 500)
        recs: list[dict[str, Any]] = []
        try:
            rows = execute_query(
                """
                SELECT count() AS automated_sessions,
                       sum(total_cost_cents) AS total_cost,
                       max(session_cost) AS max_session_cost
                FROM (
                    SELECT session_id,
                           sum(total_cost_cents) AS session_cost,
                           min(turn_number) AS first_turn,
                           count() AS turns
                    FROM llm_requests
                    WHERE workspace_id = {workspace_id:UInt32}
                      AND source = 'daemon'
                      AND toDate(timestamp) >= {start_date:Date}
                    GROUP BY session_id
                    HAVING session_cost >= {min_cost:UInt32} AND turns >= 3
                )
                HAVING total_cost >= {min_total:UInt32}
                """,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "min_cost": min_cost_cents // 5,
                    "min_total": min_cost_cents,
                },
            )
            for row in rows.result_rows:
                automated_sessions = int(row[0] or 0)
                total_cost = int(row[1] or 0)
                max_session_cost = int(row[2] or 0)
                if total_cost < min_cost_cents:
                    continue
                recs.append({
                    "rule_id": rule.id, "tool_name": "",
                    "title": rule.title,
                    "description": (
                        f"Automated review sessions cost ${total_cost / 100:.2f} total "
                        f"({automated_sessions} sessions, max ${max_session_cost / 100:.2f}/session). "
                        f"Without a per-session token budget, automated review jobs can spiral. "
                        f"Set `--max-turns` and `--output-limit` when running Claude in CI/CD pipelines."
                    ),
                    "severity": "medium",
                    "estimated_savings_cents_monthly": int(total_cost * 0.3 * 4),
                    "estimated_savings_label": "Set --max-turns and token limits on automated review jobs",
                    "evidence": {
                        "automated_sessions": automated_sessions,
                        "total_cost_cents": total_cost,
                        "max_session_cost_cents": max_session_cost,
                    },
                    "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
                    "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
                })
        except Exception as exc:
            logger.warning("CR-04 detection failed: %s", exc)
        return recs
