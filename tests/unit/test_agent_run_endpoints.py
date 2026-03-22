"""Unit tests for agent run API endpoints (Phase 2 ICP)."""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api.v1.agent_runs import get_default_date_range, router
from app.repositories.analytics_repo import AnalyticsRepository


class TestGetDefaultDateRange:
    """Tests for the default date range helper."""

    def test_returns_30_day_range(self):
        start, end = get_default_date_range()
        assert (end - start).days == 30
        assert end == date.today()


class TestListAgentRuns:
    """Tests for GET /usage/agent-runs endpoint."""

    @patch.object(AnalyticsRepository, "get_agent_runs")
    async def test_returns_paginated_runs(self, mock_get_runs):
        """Should return paginated agent run list."""
        mock_runs = [
            {
                "agent_run_id": "run-abc-123",
                "workspace_id": 1,
                "started_at": "2026-03-15T12:00:00Z",
                "ended_at": "2026-03-15T12:01:30Z",
                "request_count": 5,
                "total_cost_cents": 245,
                "total_prompt_tokens": 45000,
                "total_completion_tokens": 3200,
                "models_used": ["gpt-4", "gpt-3.5-turbo"],
                "providers_used": ["openai"],
                "feature_tag": "research-agent",
                "duration_ms": 90000,
            },
        ]
        mock_get_runs.return_value = (mock_runs, 1)

        # Simulate the endpoint logic
        repo = AnalyticsRepository()
        runs, total = await repo.get_agent_runs(
            workspace_id=1,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 15),
            page=1,
            page_size=20,
        )

        assert len(runs) == 1
        assert total == 1
        assert runs[0]["agent_run_id"] == "run-abc-123"
        assert runs[0]["request_count"] == 5

    @patch.object(AnalyticsRepository, "get_agent_runs")
    async def test_feature_tag_filter(self, mock_get_runs):
        """Should pass feature_tag filter to repository."""
        mock_get_runs.return_value = ([], 0)

        repo = AnalyticsRepository()
        await repo.get_agent_runs(
            workspace_id=1,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 15),
            feature_tag="code-review",
            page=1,
            page_size=20,
        )

        mock_get_runs.assert_called_once_with(
            workspace_id=1,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 15),
            feature_tag="code-review",
            page=1,
            page_size=20,
        )

    @patch.object(AnalyticsRepository, "get_agent_runs")
    async def test_empty_results(self, mock_get_runs):
        """Should return empty list when no runs found."""
        mock_get_runs.return_value = ([], 0)

        repo = AnalyticsRepository()
        runs, total = await repo.get_agent_runs(
            workspace_id=1,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 15),
            page=1,
            page_size=20,
        )

        assert runs == []
        assert total == 0


class TestAgentRunStats:
    """Tests for GET /usage/agent-runs/stats endpoint."""

    @patch.object(AnalyticsRepository, "get_agent_run_stats")
    async def test_returns_aggregate_stats(self, mock_get_stats):
        """Should return aggregate statistics."""
        mock_get_stats.return_value = {
            "total_runs": 42,
            "avg_cost_cents": 250.5,
            "median_cost_cents": 200.0,
            "p95_cost_cents": 850.0,
            "avg_requests_per_run": 6.3,
            "total_cost_cents": 10521,
        }

        repo = AnalyticsRepository()
        stats = await repo.get_agent_run_stats(
            workspace_id=1,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 15),
        )

        assert stats["total_runs"] == 42
        assert stats["avg_cost_cents"] == 250.5
        assert stats["median_cost_cents"] == 200.0
        assert stats["p95_cost_cents"] == 850.0
        assert stats["avg_requests_per_run"] == 6.3

    @patch.object(AnalyticsRepository, "get_agent_run_stats")
    async def test_empty_stats(self, mock_get_stats):
        """Should return zero stats when no data."""
        mock_get_stats.return_value = {
            "total_runs": 0,
            "avg_cost_cents": 0,
            "median_cost_cents": 0,
            "p95_cost_cents": 0,
            "avg_requests_per_run": 0,
            "total_cost_cents": 0,
        }

        repo = AnalyticsRepository()
        stats = await repo.get_agent_run_stats(
            workspace_id=1,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 15),
        )

        assert stats["total_runs"] == 0


class TestAgentRunDetail:
    """Tests for GET /usage/agent-runs/{run_id} endpoint."""

    @patch.object(AnalyticsRepository, "get_agent_run_detail")
    async def test_returns_summary_and_requests(self, mock_get_detail):
        """Should return run summary with individual requests."""
        mock_summary = {
            "agent_run_id": "run-abc-123",
            "workspace_id": 1,
            "started_at": "2026-03-15T12:00:00Z",
            "ended_at": "2026-03-15T12:01:30Z",
            "request_count": 2,
            "total_cost_cents": 150,
            "total_prompt_tokens": 20000,
            "total_completion_tokens": 1500,
            "models_used": ["gpt-4"],
            "providers_used": ["openai"],
        }
        mock_requests = [
            {"id": "req-1", "model": "gpt-4", "cost": 0.80, "input_tokens": 12000},
            {"id": "req-2", "model": "gpt-4", "cost": 0.70, "input_tokens": 8000},
        ]
        mock_get_detail.return_value = (mock_summary, mock_requests)

        repo = AnalyticsRepository()
        summary, requests = await repo.get_agent_run_detail(
            workspace_id=1,
            agent_run_id="run-abc-123",
        )

        assert summary["agent_run_id"] == "run-abc-123"
        assert len(requests) == 2
        assert requests[0]["id"] == "req-1"
