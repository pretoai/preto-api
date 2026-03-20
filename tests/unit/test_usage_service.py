"""Unit tests for UsageService.

All external dependencies are mocked:
- app.core.redis.get_cache / set_cache
- app.repositories.analytics_repo.AnalyticsRepository
"""

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.services.usage_service import UsageService


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

WORKSPACE_ID = 7
START_DATE = date(2026, 3, 1)
END_DATE = date(2026, 3, 18)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_service() -> tuple[UsageService, object]:
    """Return a UsageService with a fully mocked analytics repo."""
    service = UsageService.__new__(UsageService)

    mock_repo = AsyncMock()
    mock_repo.get_usage_by_model_trend = AsyncMock(return_value=[
        {"date": "2026-03-01", "provider": "openai", "model": "gpt-4",
         "cost_cents": 1000, "request_count": 50, "total_tokens": 20000},
    ])
    mock_repo.get_cost_by_model = AsyncMock(return_value=[
        {"provider": "openai", "model": "gpt-4", "cost_cents": 6000,
         "request_count": 200, "total_tokens": 120000},
    ])
    mock_repo.get_usage_by_feature = AsyncMock(return_value=[
        {"feature": "chat", "cost_cents": 5000, "request_count": 300, "total_tokens": 90000},
    ])
    mock_repo.get_usage_by_end_user = AsyncMock(return_value=[
        {"end_user_id": "user_123", "cost_cents": 2000, "request_count": 100, "total_tokens": 40000},
    ])
    mock_repo.get_usage_by_environment = AsyncMock(return_value=[
        {"environment": "production", "cost_cents": 9000, "request_count": 450, "total_tokens": 180000},
    ])
    mock_repo.get_cost_by_day = AsyncMock(return_value=[
        {"date": "2026-03-01", "cost_cents": 300, "request_count": 15},
        {"date": "2026-03-02", "cost_cents": 400, "request_count": 20},
        {"date": "2026-03-03", "cost_cents": 200, "request_count": 10},
    ])
    mock_repo.get_usage_by_hour = AsyncMock(return_value=[
        {"hour": h, "request_count": 10 if h != 10 else 100,
         "cost_cents": 100 if h != 10 else 1000, "avg_latency": 50.0}
        for h in range(24)
    ])

    service.analytics_repo = mock_repo
    return service, mock_repo


# ---------------------------------------------------------------------------
# get_usage_by_model
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_model_cache_miss_calls_repo() -> None:
    """Cache miss → repo methods are called and result is cached."""
    service, mock_repo = make_service()
    mock_set = AsyncMock()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=mock_set),
    ):
        result = await service.get_usage_by_model(WORKSPACE_ID, START_DATE, END_DATE)

    mock_repo.get_usage_by_model_trend.assert_called_once()
    mock_repo.get_cost_by_model.assert_called_once()
    assert "trend" in result
    assert "summary" in result
    mock_set.assert_called_once()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_model_cache_hit_skips_repo() -> None:
    """Cache hit → repo is NOT called, cached value is returned directly."""
    cached = {"trend": [], "summary": [{"provider": "openai", "model": "gpt-4"}]}
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()) as mock_set,
    ):
        result = await service.get_usage_by_model(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached
    mock_repo.get_usage_by_model_trend.assert_not_called()
    mock_repo.get_cost_by_model.assert_not_called()
    mock_set.assert_not_called()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_model_result_structure() -> None:
    """Result should have 'trend' (list) and 'summary' (list) keys."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_model(WORKSPACE_ID, START_DATE, END_DATE)

    assert isinstance(result["trend"], list)
    assert isinstance(result["summary"], list)


# ---------------------------------------------------------------------------
# get_usage_by_feature
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_feature_cache_miss_calls_repo() -> None:
    """Cache miss → repo.get_usage_by_feature is called."""
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_feature(WORKSPACE_ID, START_DATE, END_DATE)

    mock_repo.get_usage_by_feature.assert_called_once_with(WORKSPACE_ID, START_DATE, END_DATE)
    assert "breakdown" in result
    assert isinstance(result["breakdown"], list)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_feature_cache_hit_skips_repo() -> None:
    """Cache hit → repo is not called."""
    cached = {"breakdown": [{"feature": "chat", "cost_cents": 5000}]}
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_feature(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached
    mock_repo.get_usage_by_feature.assert_not_called()


# ---------------------------------------------------------------------------
# get_usage_by_user
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_user_returns_data() -> None:
    """get_usage_by_user returns a dict with 'users' key containing end-user breakdown."""
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_user(WORKSPACE_ID, START_DATE, END_DATE)

    mock_repo.get_usage_by_end_user.assert_called_once_with(WORKSPACE_ID, START_DATE, END_DATE)
    assert "users" in result
    assert isinstance(result["users"], list)
    assert result["users"][0]["end_user_id"] == "user_123"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_user_cache_hit_skips_repo() -> None:
    """Cache hit → repo.get_usage_by_end_user is not called."""
    cached = {"users": [{"end_user_id": "u1", "cost_cents": 100}]}
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_user(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached
    mock_repo.get_usage_by_end_user.assert_not_called()


# ---------------------------------------------------------------------------
# get_usage_by_environment
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_environment_returns_data() -> None:
    """get_usage_by_environment returns a dict with 'breakdown' key."""
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_environment(WORKSPACE_ID, START_DATE, END_DATE)

    mock_repo.get_usage_by_environment.assert_called_once_with(WORKSPACE_ID, START_DATE, END_DATE)
    assert "breakdown" in result
    assert result["breakdown"][0]["environment"] == "production"


# ---------------------------------------------------------------------------
# get_usage_by_day (spike detection)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_day_adds_is_spike_field() -> None:
    """Each day entry should have an 'is_spike' boolean field added."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_day(WORKSPACE_ID, START_DATE, END_DATE)

    daily = result["daily_usage"]
    assert all("is_spike" in day for day in daily)
    assert all(isinstance(day["is_spike"], bool) for day in daily)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_day_spike_detection_logic() -> None:
    """A day >50% above the rolling average should be flagged as a spike."""
    service = UsageService.__new__(UsageService)
    mock_repo = AsyncMock()

    # Day 3 is a clear spike: 10x the average of days 1-2
    mock_repo.get_cost_by_day = AsyncMock(return_value=[
        {"date": "2026-03-01", "cost_cents": 100, "request_count": 5},
        {"date": "2026-03-02", "cost_cents": 100, "request_count": 5},
        {"date": "2026-03-03", "cost_cents": 1000, "request_count": 50},  # spike
    ])
    service.analytics_repo = mock_repo

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_day(WORKSPACE_ID, START_DATE, END_DATE)

    daily = result["daily_usage"]
    assert daily[0]["is_spike"] is False
    assert daily[1]["is_spike"] is False
    assert daily[2]["is_spike"] is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_day_cache_hit_skips_repo() -> None:
    """Cache hit → repo.get_cost_by_day is not called."""
    cached = {"daily_usage": [{"date": "2026-03-01", "cost_cents": 200, "is_spike": False}]}
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_day(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached
    mock_repo.get_cost_by_day.assert_not_called()


# ---------------------------------------------------------------------------
# get_usage_by_hour (insights generation)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_hour_returns_hourly_data_and_insights() -> None:
    """get_usage_by_hour should return hourly_usage list and insights list."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_hour(WORKSPACE_ID, START_DATE, END_DATE)

    assert "hourly_usage" in result
    assert "insights" in result
    assert isinstance(result["hourly_usage"], list)
    assert isinstance(result["insights"], list)
    assert len(result["insights"]) > 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_usage_by_hour_cache_hit_skips_repo() -> None:
    """Cache hit → repo.get_usage_by_hour is not called."""
    cached = {
        "hourly_usage": [{"hour": 10, "request_count": 100}],
        "insights": ["Peak usage hour: 10:00"],
    }
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=cached)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.get_usage_by_hour(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == cached
    mock_repo.get_usage_by_hour.assert_not_called()


# ---------------------------------------------------------------------------
# _generate_hourly_insights (pure logic, no I/O)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_generate_hourly_insights_peak_hour() -> None:
    """Clear peak at hour 10 should appear in the first insight."""
    usage_service = UsageService.__new__(UsageService)

    hourly_data = [
        {"hour": h, "request_count": 10 if h != 10 else 100, "cost_cents": 1000, "avg_latency": 50}
        for h in range(24)
    ]

    insights = usage_service._generate_hourly_insights(hourly_data)

    assert len(insights) > 0
    assert "10:00" in insights[0]
    assert "Peak usage hour" in insights[0]


@pytest.mark.unit
def test_generate_hourly_insights_clustering() -> None:
    """Cluster of high-usage hours (9–13) should generate a clustering insight."""
    usage_service = UsageService.__new__(UsageService)

    hourly_data = []
    for h in range(24):
        count = 50 if 9 <= h <= 13 else 5
        hourly_data.append({
            "hour": h,
            "request_count": count,
            "cost_cents": count * 10,
            "avg_latency": 50,
        })

    insights = usage_service._generate_hourly_insights(hourly_data)

    assert len(insights) >= 2
    clustering = [i for i in insights if "occurs between" in i]
    assert len(clustering) > 0


@pytest.mark.unit
def test_generate_hourly_insights_empty_data() -> None:
    """Empty hourly data should return a single 'no data' insight."""
    usage_service = UsageService.__new__(UsageService)
    insights = usage_service._generate_hourly_insights([])

    assert len(insights) == 1
    assert "No data available" in insights[0]


@pytest.mark.unit
def test_generate_hourly_insights_low_usage_hour_detected() -> None:
    """A very-low-traffic hour (<20% of avg) should appear in insights."""
    usage_service = UsageService.__new__(UsageService)

    # All hours have 100 requests except hour 3 which has 0
    hourly_data = [
        {"hour": h, "request_count": 0 if h == 3 else 100, "cost_cents": 500, "avg_latency": 40.0}
        for h in range(24)
    ]

    insights = usage_service._generate_hourly_insights(hourly_data)

    # The very low hour insight should be present
    low_hour_insights = [i for i in insights if "Lowest" in i or "3:00" in i]
    assert len(low_hour_insights) > 0


@pytest.mark.unit
def test_generate_hourly_insights_peak_percentage_calculation() -> None:
    """Peak percentage = (peak_count / total) * 100, reported to 1 decimal place."""
    usage_service = UsageService.__new__(UsageService)

    # total = 23 * 10 + 50 = 280; peak at hour 5 = 50 → 17.9%
    hourly_data = [
        {"hour": h, "request_count": 50 if h == 5 else 10, "cost_cents": 100, "avg_latency": 30.0}
        for h in range(24)
    ]

    insights = usage_service._generate_hourly_insights(hourly_data)

    # First insight should contain the percentage
    assert "5:00" in insights[0]
    # Verify 17.9% appears (50/280 ≈ 17.857...)
    assert "17.9%" in insights[0]


# ---------------------------------------------------------------------------
# export_usage_csv
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_export_csv_by_model_returns_string() -> None:
    """export_usage_csv with view='by-model' should return a CSV string."""
    service, mock_repo = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.export_usage_csv(WORKSPACE_ID, START_DATE, END_DATE, view="by-model")

    assert isinstance(result, str)
    assert "provider" in result
    assert "model" in result
    assert "cost_cents" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_export_csv_by_feature_contains_feature_column() -> None:
    """export_usage_csv with view='by-feature' should include 'feature' column."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.export_usage_csv(WORKSPACE_ID, START_DATE, END_DATE, view="by-feature")

    assert isinstance(result, str)
    assert "feature" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_export_csv_by_user_contains_end_user_column() -> None:
    """export_usage_csv with view='by-user' should include 'end_user_id' column."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.export_usage_csv(WORKSPACE_ID, START_DATE, END_DATE, view="by-user")

    assert isinstance(result, str)
    assert "end_user_id" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_export_csv_by_day_contains_date_column() -> None:
    """export_usage_csv with view='by-day' should include 'date' column."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.export_usage_csv(WORKSPACE_ID, START_DATE, END_DATE, view="by-day")

    assert isinstance(result, str)
    assert "date" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_export_csv_by_hour_contains_hour_column() -> None:
    """export_usage_csv with view='by-hour' should include 'hour' column."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
    ):
        result = await service.export_usage_csv(WORKSPACE_ID, START_DATE, END_DATE, view="by-hour")

    assert isinstance(result, str)
    assert "hour" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_export_csv_invalid_view_raises_value_error() -> None:
    """export_usage_csv with an invalid view should raise ValueError."""
    service, _ = make_service()

    with (
        patch("app.services.usage_service.get_cache", new=AsyncMock(return_value=None)),
        patch("app.services.usage_service.set_cache", new=AsyncMock()),
        pytest.raises(ValueError, match="Invalid view"),
    ):
        await service.export_usage_csv(WORKSPACE_ID, START_DATE, END_DATE, view="invalid-view")
