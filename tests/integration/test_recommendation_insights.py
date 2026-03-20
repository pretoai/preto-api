"""
Integration tests for recommendation insights endpoints (WS3).

The recommendations module does not have a dedicated /insights endpoint.
Instead, insights are derived from the /recommendations/summary endpoint
which aggregates savings by category (type) and provides trend data.

Covers:
- GET /recommendations/summary — verify trend data shape
- GET /recommendations — verify top savings categories aggregation
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


def _make_mock_recommendations() -> list[dict]:
    """Create a realistic set of recommendations with varied types and savings."""
    return [
        {
            "id": 1,
            "type": "model_downgrade",
            "title": "Downgrade GPT-4 to GPT-3.5 for classification tasks",
            "description": "Classification tasks can use cheaper models.",
            "estimated_savings_cents_monthly": 15000,
            "estimated_savings_percentage": 25.0,
            "evidence": {"affected_requests": 500, "avg_quality_delta": -0.02},
            "implementation_guide": "Update model parameter in classification pipeline.",
            "implementation_difficulty": "easy",
            "status": "active",
            "implemented_at": None,
            "actual_savings_cents_monthly": None,
            "created_at": "2025-12-01T00:00:00Z",
            "expires_at": "2026-03-01T00:00:00Z",
        },
        {
            "id": 2,
            "type": "caching",
            "title": "Enable semantic caching for FAQ responses",
            "description": "Repeated FAQ queries can be served from cache.",
            "estimated_savings_cents_monthly": 8000,
            "estimated_savings_percentage": 12.0,
            "evidence": {"duplicate_ratio": 0.45, "cacheable_requests": 300},
            "implementation_guide": "Enable semantic cache with threshold 0.95.",
            "implementation_difficulty": "medium",
            "status": "active",
            "implemented_at": None,
            "actual_savings_cents_monthly": None,
            "created_at": "2025-12-01T00:00:00Z",
            "expires_at": "2026-03-01T00:00:00Z",
        },
        {
            "id": 3,
            "type": "model_downgrade",
            "title": "Use GPT-3.5 for summarization",
            "description": "Summarization tasks can use cheaper models.",
            "estimated_savings_cents_monthly": 5000,
            "estimated_savings_percentage": 8.0,
            "evidence": {"affected_requests": 200},
            "implementation_guide": "Switch model for summarization.",
            "implementation_difficulty": "easy",
            "status": "implemented",
            "implemented_at": "2026-01-15T00:00:00Z",
            "actual_savings_cents_monthly": 4500,
            "created_at": "2025-11-15T00:00:00Z",
            "expires_at": None,
        },
        {
            "id": 4,
            "type": "prompt_compression",
            "title": "Compress system prompts for chat endpoints",
            "description": "System prompts can be compressed by 40%.",
            "estimated_savings_cents_monthly": 3000,
            "estimated_savings_percentage": 5.0,
            "evidence": {"avg_prompt_tokens": 2000, "compressible_tokens": 800},
            "implementation_guide": "Use prompt compression middleware.",
            "implementation_difficulty": "hard",
            "status": "dismissed",
            "implemented_at": None,
            "actual_savings_cents_monthly": None,
            "created_at": "2025-11-01T00:00:00Z",
            "expires_at": None,
        },
    ]


@pytest.mark.asyncio
class TestRecommendationInsights:
    """Tests for recommendation insights via summary endpoint."""

    async def test_insights_endpoint_returns_trends(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /recommendations/summary returns trend data with correct shape."""
        mock_recs = _make_mock_recommendations()

        with patch(
            "app.api.v1.recommendations.RecommendationService.get_recommendations",
            new_callable=AsyncMock,
            return_value=mock_recs,
        ):
            response = await client.get(
                "/api/v1/recommendations/summary",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()

        # Verify summary shape
        assert "total_recommendations" in data
        assert "active_recommendations" in data
        assert "implemented_recommendations" in data
        assert "dismissed_recommendations" in data
        assert "total_estimated_savings_cents_monthly" in data
        assert "total_actual_savings_cents_monthly" in data

        # Verify counts match our mock data
        assert data["total_recommendations"] == 4
        assert data["active_recommendations"] == 2  # id 1, 2
        assert data["implemented_recommendations"] == 1  # id 3
        assert data["dismissed_recommendations"] == 1  # id 4

        # Verify estimated savings = sum of active recs
        # id 1: 15000 + id 2: 8000 = 23000
        assert data["total_estimated_savings_cents_monthly"] == 23000

        # Verify actual savings from implemented recs
        # id 3: 4500
        assert data["total_actual_savings_cents_monthly"] == 4500

    async def test_insights_top_categories(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /recommendations returns data that can be aggregated by type (category)."""
        mock_recs = _make_mock_recommendations()

        with patch(
            "app.api.v1.recommendations.RecommendationService.get_recommendations",
            new_callable=AsyncMock,
            return_value=mock_recs,
        ):
            response = await client.get(
                "/api/v1/recommendations",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 4

        # Aggregate savings by category (type) to verify top categories
        category_savings: dict[str, int] = {}
        for rec in data:
            rec_type = rec["type"]
            savings = rec["estimated_savings_cents_monthly"]
            category_savings[rec_type] = category_savings.get(rec_type, 0) + savings

        # model_downgrade should be the top category: 15000 + 5000 = 20000
        assert "model_downgrade" in category_savings
        assert category_savings["model_downgrade"] == 20000

        # caching: 8000
        assert "caching" in category_savings
        assert category_savings["caching"] == 8000

        # prompt_compression: 3000
        assert "prompt_compression" in category_savings
        assert category_savings["prompt_compression"] == 3000

        # Sorted by savings (descending), model_downgrade is top
        sorted_categories = sorted(
            category_savings.items(), key=lambda x: x[1], reverse=True
        )
        assert sorted_categories[0][0] == "model_downgrade"
        assert sorted_categories[1][0] == "caching"
        assert sorted_categories[2][0] == "prompt_compression"

    async def test_insights_empty_workspace(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Summary endpoint returns zeros for workspace with no recommendations."""
        with patch(
            "app.api.v1.recommendations.RecommendationService.get_recommendations",
            new_callable=AsyncMock,
            return_value=[],
        ):
            response = await client.get(
                "/api/v1/recommendations/summary",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["total_recommendations"] == 0
        assert data["active_recommendations"] == 0
        assert data["implemented_recommendations"] == 0
        assert data["dismissed_recommendations"] == 0
        assert data["total_estimated_savings_cents_monthly"] == 0
        assert data["total_actual_savings_cents_monthly"] == 0
