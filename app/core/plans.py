"""Plan configuration for billing and pricing."""

from dataclasses import dataclass

from app.core.constants import PlanTier


@dataclass
class PlanConfig:
    """Configuration for a subscription plan."""

    tier: PlanTier
    display_name: str
    price_usd_monthly: float
    price_inr_monthly: float  # Razorpay billing amount
    max_requests: int  # -1 for unlimited
    max_members: int  # -1 for unlimited
    max_workspaces: int  # -1 for unlimited
    data_retention_days: int
    support_level: str  # "community", "email", "priority"


PLAN_CONFIGS: dict[PlanTier, PlanConfig] = {
    PlanTier.FREE: PlanConfig(
        tier=PlanTier.FREE,
        display_name="Free",
        price_usd_monthly=0.0,
        price_inr_monthly=0.0,
        max_requests=10_000,
        max_members=1,
        max_workspaces=1,
        data_retention_days=30,
        support_level="community",
    ),
    PlanTier.PRO: PlanConfig(
        tier=PlanTier.PRO,
        display_name="Pro",
        price_usd_monthly=49.0,
        price_inr_monthly=3999.0,
        max_requests=250_000,
        max_members=5,
        max_workspaces=3,
        data_retention_days=90,
        support_level="email",
    ),
    PlanTier.BUSINESS: PlanConfig(
        tier=PlanTier.BUSINESS,
        display_name="Business",
        price_usd_monthly=199.0,
        price_inr_monthly=15999.0,
        max_requests=2_000_000,
        max_members=-1,
        max_workspaces=-1,
        data_retention_days=365,
        support_level="priority",
    ),
    PlanTier.SCALE: PlanConfig(
        tier=PlanTier.SCALE,
        display_name="Scale",
        price_usd_monthly=999.0,
        price_inr_monthly=79999.0,
        max_requests=10_000_000,
        max_members=-1,
        max_workspaces=-1,
        data_retention_days=730,
        support_level="priority",
    ),
}

_TIER_ORDER = [PlanTier.FREE, PlanTier.PRO, PlanTier.BUSINESS, PlanTier.SCALE]


def get_plan_config(tier: str | PlanTier) -> PlanConfig:
    """Get plan configuration for a tier.

    Args:
        tier: Plan tier string or enum value.

    Returns:
        PlanConfig for the tier.

    Raises:
        ValueError: If tier is not recognized.
    """
    plan_tier = PlanTier(tier) if isinstance(tier, str) else tier
    config = PLAN_CONFIGS.get(plan_tier)
    if config is None:
        raise ValueError(f"Unknown plan tier: {tier}")
    return config


def is_upgrade(current: str | PlanTier, target: str | PlanTier) -> bool:
    """Return True if moving from current → target is an upgrade."""
    current_tier = PlanTier(current) if isinstance(current, str) else current
    target_tier = PlanTier(target) if isinstance(target, str) else target
    return _TIER_ORDER.index(target_tier) > _TIER_ORDER.index(current_tier)


def is_downgrade(current: str | PlanTier, target: str | PlanTier) -> bool:
    """Return True if moving from current → target is a downgrade."""
    current_tier = PlanTier(current) if isinstance(current, str) else current
    target_tier = PlanTier(target) if isinstance(target, str) else target
    return _TIER_ORDER.index(target_tier) < _TIER_ORDER.index(current_tier)
