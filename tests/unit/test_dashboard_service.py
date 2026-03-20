"""Unit tests for DashboardService.

All external dependencies are mocked:
- app.core.redis.get_cache / set_cache / delete_cache_pattern
- app.repositories.analytics_repo.AnalyticsRepository
"""

from datetime import date
from unittest.mock import AsyncMock, call, patch

import pytest

from app.services.dashboard_service import DashboardService


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

WORKSPACE_ID = 10
START_DATE = date(2026, 3, 1)
END_DATE = date(2026, 3, 18)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_service_with_mocked_repo(
    *,
    total_cost: int = 10000,
    total_requests: int = 500,
    total_tokens: int = 200000,
    avg_latency: float = 350.0,
    prev_cost: int = 8000,
    prev_requests: int = 400,
    cost_by_day: list | None = None,
    cost_by_model: list | None = None,
    recent_requests: list | None = None,
) -> tuple[DashboardService, object]:
    """Return a DashboardService whose analytics_repo is fully mocked."""
    service = DashboardService.__new__(DashboardService)

    mock_repo = AsyncMock()
    mock_repo.get_total_cost = AsyncMock(side_effect=[total_cost, prev_cost])
    mock_repo.get_total_requests = AsyncMock(side_effect=[total_requests, prev_requests])
    mock_repo.get_total_tokens = AsyncMock(return_value=total_tokens)
    mock_repo.get_average_latency = AsyncMock(return_value=avg_latency)
    mock_repo.get_cost_by_day = AsyncMock(
        return_value=cost_by_day
        or [
            {"date": "2026-03-01", "cost_cents": 500, "request_count": 25},
            {"date": "2026-03-02", "cost_cents": 700, "request_count": 35},
        ]
    )
    mock_repo.get_cost_by_model = AsyncMock(
        return_value=cost_by_model
        or [
            {"provider": "openai", "model": "gpt-4", "cost_cents": 6000, "request_count": 200, "total_tokens": 120000},
        ]
    )
    mock_repo.get_recent_requests = AsyncMock(
        return_value=recent_requests
        or [
            {"request_id": "r1", "timestamp": "2026-03-18T12:00:00", "provider": "openai",
             "model": "gpt-4", "feature": "chat", "cost_cents": 50, "total_tokens": 400, "status": 200},
        ]
    )

    service.analytics_repo = mock_repo
    return service, mock_repo


# ---------------------------------------------------------------------------
# get_kpis
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_kpis_returns_expected_structure() -> None:
    """get_kpis should return a dict with all required KPI keys."""
    service, _ = make_service_with_mocked_repo()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_kpis(WORKSPACE_ID, START_DATE, END_DATE)

    assert "total_cost_cents" in result
    assert "total_requests" in result
    assert "total_tokens" in result
    assert "avg_latency_ms" in result
    assert "cost_change_percent" in result
    assert "requests_change_percent" in result

    assert result["total_cost_cents"] == 10000
    assert result["total_requests"] == 500
    assert result["total_tokens"] == 200000
    assert result["avg_latency_ms"] == 350.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_kpis_uses_cache() -> None:
    """When get_cache returns data, analytics_repo methods should NOT be called."""
    cached_data = {
        "total_cost_cents": 9999,
        "total_requests": 111,
        "total_tokens": 50000,
        "avg_latency_ms": 200.0,
        "cost_change_percent": 5.0,
        "requests_change_percent": -2.0,
    }
    service, mock_repo = make_service_with_mocked_repo()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=cached_data)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()) as mock_set,
    ):
        result = await service.get_kpis(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached_data
    mock_repo.get_total_cost.assert_not_called()
    mock_repo.get_total_requests.assert_not_called()
    mock_repo.get_total_tokens.assert_not_called()
    mock_repo.get_average_latency.assert_not_called()
    mock_set.assert_not_called()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_kpis_sets_cache_on_miss() -> None:
    """When get_cache returns None, set_cache should be called with ttl=300."""
    service, _ = make_service_with_mocked_repo()
    mock_set_cache = AsyncMock()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=mock_set_cache),
    ):
        result = await service.get_kpis(WORKSPACE_ID, START_DATE, END_DATE)

    mock_set_cache.assert_called_once()
    call_args = mock_set_cache.call_args
    # set_cache(cache_key, result, ttl=300)
    assert call_args.kwargs.get("ttl") == 300 or call_args.args[2] == 300
    # The value passed to set_cache should match the returned result
    stored_value = call_args.args[1] if len(call_args.args) > 1 else call_args.kwargs["value"]
    assert stored_value == result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_kpis_percentage_change_computed_correctly() -> None:
    """cost_change_percent should reflect ((new - old) / old) * 100."""
    # current=12000, prev=10000 → +20%
    service, _ = make_service_with_mocked_repo(total_cost=12000, prev_cost=10000)

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_kpis(WORKSPACE_ID, START_DATE, END_DATE)

    assert result["cost_change_percent"] == pytest.approx(20.0)


# ---------------------------------------------------------------------------
# get_cost_trend
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_cost_trend_returns_list() -> None:
    """get_cost_trend should return a list from the analytics repo."""
    expected = [
        {"date": "2026-03-01", "cost_cents": 500, "request_count": 25},
        {"date": "2026-03-02", "cost_cents": 600, "request_count": 30},
    ]
    service, mock_repo = make_service_with_mocked_repo(cost_by_day=expected)
    mock_repo.get_cost_by_day = AsyncMock(return_value=expected)

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_cost_trend(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == expected
    mock_repo.get_cost_by_day.assert_called_once_with(WORKSPACE_ID, START_DATE, END_DATE)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_cost_trend_uses_cache() -> None:
    """When cache is warm, get_cost_by_day should not be called."""
    cached = [{"date": "2026-03-01", "cost_cents": 500, "request_count": 25}]
    service, mock_repo = make_service_with_mocked_repo()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_cost_trend(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached
    mock_repo.get_cost_by_day.assert_not_called()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_cost_trend_sets_cache_with_600_ttl() -> None:
    """On cache miss, set_cache should be called with ttl=600."""
    service, _ = make_service_with_mocked_repo()
    mock_set = AsyncMock()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=mock_set),
    ):
        await service.get_cost_trend(WORKSPACE_ID, START_DATE, END_DATE)

    mock_set.assert_called_once()
    call_args = mock_set.call_args
    ttl = call_args.kwargs.get("ttl") or call_args.args[2]
    assert ttl == 600


# ---------------------------------------------------------------------------
# get_cost_by_model
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_cost_by_model_returns_list() -> None:
    """get_cost_by_model should return a list from the analytics repo."""
    expected = [
        {"provider": "openai", "model": "gpt-4", "cost_cents": 8000, "request_count": 300, "total_tokens": 150000},
    ]
    service, mock_repo = make_service_with_mocked_repo(cost_by_model=expected)
    mock_repo.get_cost_by_model = AsyncMock(return_value=expected)

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_cost_by_model(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == expected
    mock_repo.get_cost_by_model.assert_called_once_with(WORKSPACE_ID, START_DATE, END_DATE)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_cost_by_model_uses_cache() -> None:
    """When cache is warm, get_cost_by_model repo method should not be called."""
    cached = [{"provider": "openai", "model": "gpt-4", "cost_cents": 6000}]
    service, mock_repo = make_service_with_mocked_repo()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_cost_by_model(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached
    mock_repo.get_cost_by_model.assert_not_called()


# ---------------------------------------------------------------------------
# get_recent_activity
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_recent_activity_returns_list() -> None:
    """get_recent_activity should return a list and call get_recent_requests with limit=10."""
    expected = [
        {"request_id": "r1", "timestamp": "2026-03-18T12:00:00", "provider": "openai",
         "model": "gpt-4", "feature": "chat", "cost_cents": 50, "total_tokens": 400, "status": 200},
        {"request_id": "r2", "timestamp": "2026-03-18T11:55:00", "provider": "anthropic",
         "model": "claude-3-opus", "feature": "chat", "cost_cents": 80, "total_tokens": 600, "status": 200},
    ]
    service, mock_repo = make_service_with_mocked_repo(recent_requests=expected)
    mock_repo.get_recent_requests = AsyncMock(return_value=expected)

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_recent_activity(WORKSPACE_ID)

    assert result == expected
    mock_repo.get_recent_requests.assert_called_once_with(WORKSPACE_ID, limit=10)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_recent_activity_uses_cache() -> None:
    """When cache is warm, get_recent_requests should not be called."""
    cached = [{"request_id": "r1"}]
    service, mock_repo = make_service_with_mocked_repo()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.dashboard_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_recent_activity(WORKSPACE_ID)

    assert result == cached
    mock_repo.get_recent_requests.assert_not_called()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_recent_activity_sets_cache_with_60_ttl() -> None:
    """On cache miss, recent activity should be cached with ttl=60."""
    service, _ = make_service_with_mocked_repo()
    mock_set = AsyncMock()

    with (
        patch("app.services.dashboard_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.dashboard_service.set_cache", new=mock_set),
    ):
        await service.get_recent_activity(WORKSPACE_ID)

    mock_set.assert_called_once()
    call_args = mock_set.call_args
    ttl = call_args.kwargs.get("ttl") or call_args.args[2]
    assert ttl == 60


# ---------------------------------------------------------------------------
# _calculate_percentage_change
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_calculate_percentage_change_positive() -> None:
    """Increase from 1000 to 1200 → +20%."""
    service = DashboardService.__new__(DashboardService)
    result = service._calculate_percentage_change(1000, 1200)
    assert result == pytest.approx(20.0)


@pytest.mark.unit
def test_calculate_percentage_change_negative() -> None:
    """Decrease from 1000 to 800 → -20%."""
    service = DashboardService.__new__(DashboardService)
    result = service._calculate_percentage_change(1000, 800)
    assert result == pytest.approx(-20.0)


@pytest.mark.unit
def test_calculate_percentage_change_from_zero_with_new_value() -> None:
    """Old=0, new=100 → 100.0 (special case: anything from zero is full growth)."""
    service = DashboardService.__new__(DashboardService)
    result = service._calculate_percentage_change(0, 100)
    assert result == 100.0


@pytest.mark.unit
def test_calculate_percentage_change_both_zero() -> None:
    """Old=0, new=0 → 0.0."""
    service = DashboardService.__new__(DashboardService)
    result = service._calculate_percentage_change(0, 0)
    assert result == 0.0


@pytest.mark.unit
def test_calculate_percentage_change_no_change() -> None:
    """Same value old and new → 0.0%."""
    service = DashboardService.__new__(DashboardService)
    result = service._calculate_percentage_change(500, 500)
    assert result == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# invalidate_cache
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_invalidate_cache_calls_delete_pattern() -> None:
    """invalidate_cache should call delete_cache_pattern twice for the workspace."""
    service = DashboardService.__new__(DashboardService)
    mock_delete = AsyncMock()

    with patch("app.services.dashboard_service.delete_cache_pattern", new=mock_delete):
        await service.invalidate_cache(WORKSPACE_ID)

    assert mock_delete.call_count == 2
    calls = mock_delete.call_args_list
    called_patterns = [c.args[0] for c in calls]
    assert f"dashboard:*:{WORKSPACE_ID}:*" in called_patterns
    assert f"dashboard:*:{WORKSPACE_ID}" in called_patterns


@pytest.mark.unit
@pytest.mark.asyncio
async def test_invalidate_cache_uses_correct_workspace_id() -> None:
    """invalidate_cache should include the provided workspace_id in the pattern."""
    service = DashboardService.__new__(DashboardService)
    mock_delete = AsyncMock()
    other_workspace_id = 999

    with patch("app.services.dashboard_service.delete_cache_pattern", new=mock_delete):
        await service.invalidate_cache(other_workspace_id)

    called_patterns = [c.args[0] for c in mock_delete.call_args_list]
    assert all(str(other_workspace_id) in pattern for pattern in called_patterns)
