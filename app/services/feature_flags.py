"""Feature flag system with plan-tier gating."""

from app.core.constants import PlanTier
from app.core.redis import get_cache


# Feature flags: flag_name -> minimum plan tier required
FEATURE_FLAGS: dict[str, PlanTier] = {
    # P0 features
    "semantic_caching": PlanTier.PRO,
    "cross_provider_fallback": PlanTier.PRO,
    # P1 features
    "per_key_budgets": PlanTier.BUSINESS,
    "tpm_rate_limiting": PlanTier.BUSINESS,
    "pii_masking": PlanTier.BUSINESS,
    "guardrails": PlanTier.BUSINESS,
    "langfuse_integration": PlanTier.PRO,
    "otel_integration": PlanTier.PRO,
    "webhook_integrations": PlanTier.BUSINESS,
    # P2 features
    "cost_forecasting": PlanTier.PRO,
    "cost_comparison": PlanTier.PRO,
    "cost_allocation": PlanTier.BUSINESS,
    "chargeback_reports": PlanTier.SCALE,
    # ML features
    "ml_recommendations": PlanTier.PRO,
    "ml_routing": PlanTier.SCALE,
}

# Plan tier ordering for comparison
_TIER_ORDER = {
    PlanTier.FREE: 0,
    PlanTier.PRO: 1,
    PlanTier.BUSINESS: 2,
    PlanTier.SCALE: 3,
}


def _tier_meets_minimum(workspace_tier: PlanTier, minimum_tier: PlanTier) -> bool:
    """Check if workspace tier meets or exceeds the minimum tier."""
    return _TIER_ORDER.get(workspace_tier, 0) >= _TIER_ORDER.get(minimum_tier, 0)


async def is_enabled(
    workspace_id: int, flag_name: str, workspace_tier: PlanTier = PlanTier.FREE
) -> bool:
    """
    Check if a feature flag is enabled for a workspace.

    Checks in order:
    1. Redis override (key: ff:{workspace_id}:{flag_name})
    2. Plan tier gating
    3. Default: False for unknown flags
    """
    # Check Redis override first
    override_key = f"ff:{workspace_id}:{flag_name}"
    override = await get_cache(override_key)
    if override is not None:
        return override == "1" or override is True

    # Check plan tier
    minimum_tier = FEATURE_FLAGS.get(flag_name)
    if minimum_tier is None:
        return False  # Unknown flag

    return _tier_meets_minimum(workspace_tier, minimum_tier)


async def set_override(workspace_id: int, flag_name: str, enabled: bool) -> None:
    """Set a Redis override for a feature flag."""
    from app.core.redis import set_cache

    override_key = f"ff:{workspace_id}:{flag_name}"
    await set_cache(override_key, "1" if enabled else "0", ttl=86400 * 30)  # 30 days


async def remove_override(workspace_id: int, flag_name: str) -> None:
    """Remove a Redis override for a feature flag."""
    from app.core.redis import delete_cache

    override_key = f"ff:{workspace_id}:{flag_name}"
    await delete_cache(override_key)
