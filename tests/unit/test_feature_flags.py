"""
Unit tests for app/services/feature_flags.py.

Tests feature flag system with plan-tier gating and Redis overrides.
"""

from unittest.mock import AsyncMock, patch

import pytest

from app.core.constants import PlanTier
from app.services.feature_flags import (
    FEATURE_FLAGS,
    _tier_meets_minimum,
    is_enabled,
    remove_override,
    set_override,
)


# ---------------------------------------------------------------------------
# test_flag_enabled_for_correct_plan_tier
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_flag_enabled_for_correct_plan_tier() -> None:
    """PRO workspace can access PRO-gated feature (semantic_caching)."""
    with patch("app.services.feature_flags.get_cache", new_callable=AsyncMock) as mock_cache:
        mock_cache.return_value = None  # No Redis override

        result = await is_enabled(
            workspace_id=1,
            flag_name="semantic_caching",
            workspace_tier=PlanTier.PRO,
        )
        assert result is True

        # BUSINESS tier should also access PRO features
        result = await is_enabled(
            workspace_id=1,
            flag_name="semantic_caching",
            workspace_tier=PlanTier.BUSINESS,
        )
        assert result is True


# ---------------------------------------------------------------------------
# test_flag_disabled_for_lower_tier
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_flag_disabled_for_lower_tier() -> None:
    """FREE workspace denied BUSINESS-gated feature (per_key_budgets)."""
    with patch("app.services.feature_flags.get_cache", new_callable=AsyncMock) as mock_cache:
        mock_cache.return_value = None  # No Redis override

        result = await is_enabled(
            workspace_id=1,
            flag_name="per_key_budgets",
            workspace_tier=PlanTier.FREE,
        )
        assert result is False

        # PRO should also be denied BUSINESS features
        result = await is_enabled(
            workspace_id=1,
            flag_name="per_key_budgets",
            workspace_tier=PlanTier.PRO,
        )
        assert result is False


# ---------------------------------------------------------------------------
# test_redis_override_enables_flag
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_redis_override_enables_flag() -> None:
    """Flag disabled by tier but enabled via Redis override."""
    with patch("app.services.feature_flags.get_cache", new_callable=AsyncMock) as mock_cache:
        # Redis override returns "1" (enabled)
        mock_cache.return_value = "1"

        # FREE workspace should NOT normally access BUSINESS feature,
        # but Redis override enables it
        result = await is_enabled(
            workspace_id=42,
            flag_name="per_key_budgets",
            workspace_tier=PlanTier.FREE,
        )
        assert result is True

        mock_cache.assert_called_once_with("ff:42:per_key_budgets")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_redis_override_disables_flag() -> None:
    """Flag enabled by tier but disabled via Redis override."""
    with patch("app.services.feature_flags.get_cache", new_callable=AsyncMock) as mock_cache:
        # Redis override returns "0" (disabled)
        mock_cache.return_value = "0"

        result = await is_enabled(
            workspace_id=42,
            flag_name="semantic_caching",
            workspace_tier=PlanTier.PRO,
        )
        assert result is False


# ---------------------------------------------------------------------------
# test_unknown_flag_returns_false
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_unknown_flag_returns_false() -> None:
    """Non-existent flag name returns False."""
    with patch("app.services.feature_flags.get_cache", new_callable=AsyncMock) as mock_cache:
        mock_cache.return_value = None

        result = await is_enabled(
            workspace_id=1,
            flag_name="this_flag_does_not_exist",
            workspace_tier=PlanTier.SCALE,
        )
        assert result is False


# ---------------------------------------------------------------------------
# Tier comparison helper
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_tier_meets_minimum() -> None:
    """Verify tier ordering logic."""
    assert _tier_meets_minimum(PlanTier.SCALE, PlanTier.FREE) is True
    assert _tier_meets_minimum(PlanTier.SCALE, PlanTier.SCALE) is True
    assert _tier_meets_minimum(PlanTier.FREE, PlanTier.PRO) is False
    assert _tier_meets_minimum(PlanTier.PRO, PlanTier.PRO) is True
    assert _tier_meets_minimum(PlanTier.FREE, PlanTier.FREE) is True


# ---------------------------------------------------------------------------
# set_override and remove_override
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_set_override() -> None:
    """set_override writes correct key/value to Redis."""
    with patch("app.services.feature_flags.set_cache", new_callable=AsyncMock) as mock_set:
        await set_override(workspace_id=10, flag_name="semantic_caching", enabled=True)
        mock_set.assert_called_once_with("ff:10:semantic_caching", "1", ttl=86400 * 30)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_remove_override() -> None:
    """remove_override deletes the correct Redis key."""
    with patch("app.services.feature_flags.delete_cache", new_callable=AsyncMock) as mock_del:
        await remove_override(workspace_id=10, flag_name="semantic_caching")
        mock_del.assert_called_once_with("ff:10:semantic_caching")
