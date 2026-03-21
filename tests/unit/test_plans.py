"""
Unit tests for app/core/plans.py and plan-related constants.

TC-PLAN-U-001 through TC-PLAN-U-008 (no DB required).

NOTE: Pricing is from the actual code, not the design spec:
  - PRO  = $49/mo  (spec said $99)
  - BUSINESS = $199/mo (spec said $399)
  - FREE retention = 30 days (spec said 7)
  - SCALE retention = 730 days (spec said 365)
"""

import pytest

from app.core.constants import AlertChannel, PlanTier, can_use_alert_channel
from app.core.plans import PLAN_CONFIGS, PlanConfig, get_plan_config, is_downgrade, is_upgrade


# ---------------------------------------------------------------------------
# TC-PLAN-U-001: FREE plan configuration
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_free_plan_config() -> None:
    """TC-PLAN-U-001: FREE plan has correct limits.
    NOTE: retention=30 days in code (spec said 7 days)."""
    cfg = get_plan_config(PlanTier.FREE)

    assert cfg.price_usd_monthly == 0.0
    assert cfg.max_requests == 10_000
    assert cfg.max_members == 1
    assert cfg.max_workspaces == 1
    assert cfg.data_retention_days == 30  # NOTE: spec said 7 days
    assert cfg.support_level == "community"


# ---------------------------------------------------------------------------
# TC-PLAN-U-002: PRO plan — $49/mo
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_pro_plan_config() -> None:
    """TC-PLAN-U-002: PRO plan costs $49/mo.
    NOTE: spec said $99/mo; code has $49/mo."""
    cfg = get_plan_config(PlanTier.PRO)

    assert cfg.price_usd_monthly == 49.0  # NOTE: spec said 99.0
    assert cfg.max_requests == 250_000
    assert cfg.max_members == 5
    assert cfg.max_workspaces == 3
    assert cfg.data_retention_days == 90
    assert cfg.support_level == "email"


# ---------------------------------------------------------------------------
# TC-PLAN-U-003: BUSINESS plan — $199/mo
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_business_plan_config() -> None:
    """TC-PLAN-U-003: BUSINESS plan costs $199/mo.
    NOTE: spec said $399/mo; code has $199/mo."""
    cfg = get_plan_config(PlanTier.BUSINESS)

    assert cfg.price_usd_monthly == 199.0  # NOTE: spec said 399.0
    assert cfg.max_members == -1   # unlimited
    assert cfg.max_workspaces == -1  # unlimited
    assert cfg.data_retention_days == 365
    assert cfg.support_level == "priority"


# ---------------------------------------------------------------------------
# TC-PLAN-U-004: SCALE plan — $999/mo, 730-day retention
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_scale_plan_config() -> None:
    """TC-PLAN-U-004: SCALE plan has 730-day retention.
    NOTE: spec said 1 year; code uses 730 days (2 years)."""
    cfg = get_plan_config(PlanTier.SCALE)

    assert cfg.price_usd_monthly == 999.0
    assert cfg.max_requests == 10_000_000
    assert cfg.data_retention_days == 730  # NOTE: spec said 365 days
    assert cfg.support_level == "priority"


# ---------------------------------------------------------------------------
# TC-PLAN-U-005: Plan ordering
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_plan_retention_increases_with_tier() -> None:
    """Higher plan tier has longer data retention."""
    tiers = [PlanTier.FREE, PlanTier.PRO, PlanTier.BUSINESS, PlanTier.SCALE]
    retentions = [get_plan_config(t).data_retention_days for t in tiers]
    assert retentions == sorted(retentions)


@pytest.mark.unit
def test_plan_price_increases_with_tier() -> None:
    """Higher plan tier costs more."""
    tiers = [PlanTier.FREE, PlanTier.PRO, PlanTier.BUSINESS, PlanTier.SCALE]
    prices = [get_plan_config(t).price_usd_monthly for t in tiers]
    assert prices == sorted(prices)


# ---------------------------------------------------------------------------
# TC-PLAN-U-006: FREE plan — WEBHOOK channel not allowed
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_free_plan_email_channel_allowed() -> None:
    """FREE plan allows EMAIL channel."""
    assert can_use_alert_channel(PlanTier.FREE, AlertChannel.EMAIL) is True


@pytest.mark.unit
def test_free_plan_slack_channel_not_allowed() -> None:
    """TC-PLAN-U-006: FREE plan does not allow SLACK channel."""
    assert can_use_alert_channel(PlanTier.FREE, AlertChannel.SLACK) is False


@pytest.mark.unit
def test_free_plan_webhook_channel_not_allowed() -> None:
    """TC-PLAN-U-006: FREE plan does not allow WEBHOOK channel."""
    assert can_use_alert_channel(PlanTier.FREE, AlertChannel.WEBHOOK) is False


# ---------------------------------------------------------------------------
# TC-PLAN-U-007: PRO plan — SLACK allowed, WEBHOOK not
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_pro_plan_slack_allowed() -> None:
    """TC-PLAN-U-007: PRO plan allows SLACK channel."""
    assert can_use_alert_channel(PlanTier.PRO, AlertChannel.SLACK) is True


@pytest.mark.unit
def test_pro_plan_webhook_not_allowed() -> None:
    """TC-PLAN-U-007: PRO plan does not allow WEBHOOK channel."""
    assert can_use_alert_channel(PlanTier.PRO, AlertChannel.WEBHOOK) is False


# ---------------------------------------------------------------------------
# TC-PLAN-U-008: BUSINESS/SCALE — all channels allowed
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("tier", [PlanTier.BUSINESS, PlanTier.SCALE])
def test_business_scale_all_channels_allowed(tier: PlanTier) -> None:
    """TC-PLAN-U-008: BUSINESS and SCALE plans allow all channels."""
    for channel in AlertChannel:
        assert can_use_alert_channel(tier, channel) is True


# ---------------------------------------------------------------------------
# get_plan_config error handling
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_get_plan_config_invalid_tier_raises() -> None:
    """get_plan_config raises ValueError for unknown tier."""
    with pytest.raises(ValueError):
        get_plan_config("enterprise")  # type: ignore[arg-type]


@pytest.mark.unit
def test_get_plan_config_accepts_string() -> None:
    """get_plan_config accepts string tier value."""
    cfg = get_plan_config("pro")
    assert isinstance(cfg, PlanConfig)
    assert cfg.tier == PlanTier.PRO


@pytest.mark.unit
def test_get_plan_config_accepts_enum() -> None:
    """get_plan_config accepts PlanTier enum value."""
    cfg = get_plan_config(PlanTier.BUSINESS)
    assert cfg.tier == PlanTier.BUSINESS


# ---------------------------------------------------------------------------
# is_upgrade / is_downgrade
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "current,target,expected",
    [
        ("free", "pro", True),
        ("free", "business", True),
        ("pro", "business", True),
        ("pro", "free", False),
        ("business", "free", False),
        ("pro", "pro", False),
    ],
)
def test_is_upgrade(current: str, target: str, expected: bool) -> None:
    """is_upgrade returns True only when target tier > current tier."""
    assert is_upgrade(current, target) is expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "current,target,expected",
    [
        ("pro", "free", True),
        ("business", "pro", True),
        ("scale", "free", True),
        ("free", "pro", False),
        ("pro", "pro", False),
    ],
)
def test_is_downgrade(current: str, target: str, expected: bool) -> None:
    """is_downgrade returns True only when target tier < current tier."""
    assert is_downgrade(current, target) is expected


# ---------------------------------------------------------------------------
# PLAN_CONFIGS completeness
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_all_tiers_have_configs() -> None:
    """Every PlanTier member has a corresponding PLAN_CONFIGS entry."""
    for tier in PlanTier:
        assert tier in PLAN_CONFIGS, f"Missing config for {tier}"


# ---------------------------------------------------------------------------
# INR pricing (Razorpay billing amounts)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_free_plan_inr_price_is_zero() -> None:
    """TC-PLAN-U-009: Free plan INR price is zero."""
    assert PLAN_CONFIGS[PlanTier.FREE].price_inr_monthly == 0.0


@pytest.mark.unit
@pytest.mark.parametrize(
    "tier, expected_inr",
    [
        (PlanTier.PRO, 3999.0),
        (PlanTier.BUSINESS, 15999.0),
        (PlanTier.SCALE, 79999.0),
    ],
)
def test_paid_plan_inr_prices(tier: PlanTier, expected_inr: float) -> None:
    """TC-PLAN-U-010: Paid plan INR prices match Razorpay setup amounts."""
    assert PLAN_CONFIGS[tier].price_inr_monthly == expected_inr


@pytest.mark.unit
def test_inr_prices_increase_with_tier() -> None:
    """TC-PLAN-U-011: INR prices increase with tier level."""
    tiers = [PlanTier.FREE, PlanTier.PRO, PlanTier.BUSINESS, PlanTier.SCALE]
    inr_prices = [PLAN_CONFIGS[t].price_inr_monthly for t in tiers]
    assert inr_prices == sorted(inr_prices)


@pytest.mark.unit
def test_same_tier_neither_upgrade_nor_downgrade() -> None:
    """TC-PLAN-U-012: Same tier is neither upgrade nor downgrade."""
    for tier in PlanTier:
        assert is_upgrade(tier, tier) is False
        assert is_downgrade(tier, tier) is False
