"""Unit tests for usage service with insights generation."""

import pytest

from app.services.usage_service import UsageService


@pytest.mark.unit
def test_generate_hourly_insights_peak_hour() -> None:
    """Test peak hour insight generation."""
    usage_service = UsageService()

    # Mock hourly data with clear peak at 10 AM
    hourly_data = [
        {"hour": h, "request_count": 10 if h != 10 else 100, "cost_cents": 1000, "avg_latency": 50}
        for h in range(24)
    ]

    insights = usage_service._generate_hourly_insights(hourly_data)

    # Should identify peak hour
    assert len(insights) > 0
    assert "10:00" in insights[0]
    assert "Peak usage hour" in insights[0]


@pytest.mark.unit
def test_generate_hourly_insights_clustering() -> None:
    """Test usage clustering insight generation."""
    usage_service = UsageService()

    # Mock hourly data with cluster from 9 AM to 1 PM
    hourly_data = []
    for h in range(24):
        if 9 <= h <= 13:
            count = 50  # High usage during business hours
        else:
            count = 5  # Low usage otherwise

        hourly_data.append({
            "hour": h,
            "request_count": count,
            "cost_cents": count * 10,
            "avg_latency": 50,
        })

    insights = usage_service._generate_hourly_insights(hourly_data)

    # Should identify clustering
    assert len(insights) >= 2
    # Check for clustering insight (percentage + time range)
    clustering_insight = [i for i in insights if "occurs between" in i]
    assert len(clustering_insight) > 0


@pytest.mark.unit
def test_generate_hourly_insights_empty_data() -> None:
    """Test insights with no data."""
    usage_service = UsageService()

    insights = usage_service._generate_hourly_insights([])

    assert len(insights) == 1
    assert "No data available" in insights[0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_export_usage_csv_format() -> None:
    """Test CSV export format (mocked)."""
    # This would require mocking ClickHouse queries
    # Placeholder for future integration test
    pass
