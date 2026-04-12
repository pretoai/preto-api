"""Credit / quota estimation utilities for developer intelligence.

Provides session efficiency scoring and subscription credit exhaustion projection.
Used by the /dev/overview and /dev/sessions endpoints.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from datetime import time as dt_time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.schemas.developer import CreditProjection

# ---------------------------------------------------------------------------
# Claude subscription plan daily token quotas (approximate)
# Source: Anthropic plan documentation
# ---------------------------------------------------------------------------

PLAN_QUOTAS: dict[str, dict[str, int] | None] = {
    "pro":    {"daily_tokens": 44_000},
    "max5":   {"daily_tokens": 220_000},
    "max_5":  {"daily_tokens": 220_000},
    "max20":  {"daily_tokens": 880_000},
    "max_20": {"daily_tokens": 880_000},
    # API / enterprise — no fixed quota, cost-based only
    "api":    None,
    "api_key": None,
}


def _get_quota(plan: str) -> dict[str, int] | None:
    return PLAN_QUOTAS.get(plan.lower())


def estimate_credits_used_pct(plan: str, tokens_used: int, period_days: int) -> float:
    """Return % of rolling 7-day quota consumed (0-100)."""
    quota = _get_quota(plan)
    if not quota:
        return 0.0
    total_budget = quota["daily_tokens"] * min(max(period_days, 1), 7)
    return min(100.0, (tokens_used / total_budget) * 100)


def project_exhaustion(
    plan: str,
    tokens_this_period: int,
    period_days: int,
    reset_date: date | None,
) -> CreditProjection:
    """Compute a CreditProjection for a subscription user.

    Args:
        plan: Plan type string, e.g. 'pro', 'max5'.
        tokens_this_period: Total tokens consumed in `period_days`.
        period_days: Number of days in the measurement window.
        reset_date: When the subscription quota resets (None for API users).

    Returns:
        CreditProjection — will_exhaust_before_reset=False when no quota applies.
    """
    from app.schemas.developer import CreditProjection

    rate_per_day = tokens_this_period // max(period_days, 1)
    quota = _get_quota(plan)

    if not quota or not reset_date:
        return CreditProjection(
            current_usage_rate_per_day=rate_per_day,
            estimated_reset_date=None,
            will_exhaust_before_reset=False,
            estimated_credits_used_pct=0.0,
            recommended_action=None,
        )

    used_pct = estimate_credits_used_pct(plan, tokens_this_period, period_days)
    days_to_reset = max((reset_date - date.today()).days, 0)
    weekly_budget = quota["daily_tokens"] * 7
    tokens_remaining = max(weekly_budget - tokens_this_period, 0)
    will_exhaust = days_to_reset > 0 and (rate_per_day * days_to_reset > tokens_remaining)

    action: str | None = None
    if will_exhaust:
        action = "Shift heavy sessions to off-peak hours for 2× credits"

    return CreditProjection(
        current_usage_rate_per_day=rate_per_day,
        estimated_reset_date=datetime.combine(reset_date, dt_time.min, tzinfo=UTC),
        will_exhaust_before_reset=will_exhaust,
        estimated_credits_used_pct=used_pct,
        recommended_action=action,
    )


# ---------------------------------------------------------------------------
# Session efficiency scoring
# ---------------------------------------------------------------------------

def calculate_session_efficiency_score(
    *,
    peak_context_pct: float,
    cache_hit_rate: float,
    compaction_count: int,
    total_file_reads: int,
    unique_files: int,
    total_input_tokens: int,
    total_output_tokens: int,
) -> tuple[int, list[str]]:
    """Score a session on a 0-100 scale and return issue labels.

    Factors (maximum penalty):
      - Context window utilisation (-20)
      - Cache hit rate              (-20)
      - Redundant file reads        (-20)
      - Compaction events           (-20)
      - Verbose output ratio        (-15)

    Returns:
        (score, issues) — score clamped to [0, 100]; issues is a list of
        short label strings that explain the biggest efficiency drags.
    """
    score = 100
    issues: list[str] = []

    # --- Context window utilisation ----------------------------------------
    if peak_context_pct > 90:
        score -= 20
        issues.append("context_bloat")
    elif peak_context_pct > 80:
        score -= 10
        issues.append("context_high")
    elif peak_context_pct > 70:
        score -= 5

    # --- Cache hit rate -------------------------------------------------------
    if cache_hit_rate < 0.30:
        score -= 20
        issues.append("cache_miss")
    elif cache_hit_rate < 0.50:
        score -= 15
    elif cache_hit_rate < 0.70:
        score -= 10
    elif cache_hit_rate < 0.85:
        score -= 5

    # --- Redundant file reads -------------------------------------------------
    if unique_files > 0:
        read_ratio = total_file_reads / unique_files
        if read_ratio > 4:
            score -= 20
            issues.append("redundant_reads")
        elif read_ratio > 3:
            score -= 15
            issues.append("redundant_reads")
        elif read_ratio > 2:
            score -= 10
        elif read_ratio > 1.5:
            score -= 5

    # --- Compaction events ---------------------------------------------------
    if compaction_count >= 3:
        score -= 20
        issues.append("excessive_compaction")
    elif compaction_count >= 2:
        score -= 15
        issues.append("compaction")
    elif compaction_count >= 1:
        score -= 10
        issues.append("compaction")

    # --- Output verbosity ----------------------------------------------------
    if total_input_tokens > 0:
        output_ratio = total_output_tokens / total_input_tokens
        if output_ratio > 3:
            score -= 15
            issues.append("verbose_output")
        elif output_ratio < 0.05:
            score -= 10

    return max(0, min(100, score)), issues
