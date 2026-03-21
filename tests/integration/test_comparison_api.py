"""
Integration tests for cost comparison API endpoints.

Covers:
- GET /api/v1/comparison/providers
- GET /api/v1/comparison/models
- GET /api/v1/comparison/what-if
"""

from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient


def _mock_ch_result(rows):
    """Create a mock ClickHouse query result."""
    mock_result = MagicMock()
    mock_result.result_rows = rows
    return mock_result


MOCK_USAGE_ROWS = [
    # model, provider, count, input_tokens, output_tokens, cost_cents
    ("gpt-4o", "openai", 100, 1_000_000, 500_000, 7500),
    ("gpt-4o-mini", "openai", 500, 5_000_000, 2_000_000, 1950),
]

MOCK_WHAT_IF_ROWS = [
    # model, input_tokens, output_tokens, cost_cents
    ("gpt-4o", 1_000_000, 500_000, 7500),
    ("gpt-4o-mini", 5_000_000, 2_000_000, 1950),
]


# ---------------------------------------------------------------------------
# test_get_provider_comparison
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestProviderComparisonEndpoint:
    """Tests for GET /api/v1/comparison/providers."""

    async def test_get_provider_comparison(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /comparison/providers returns comparison data."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _mock_ch_result(MOCK_USAGE_ROWS)

        with patch(
            "app.services.cost_comparison_service.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/comparison/providers",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert "models" in data
        assert "total_current_cost_cents" in data
        assert "potential_savings_cents" in data
        assert "potential_savings_percentage" in data
        assert data["total_current_cost_cents"] == 9450
        assert len(data["models"]) == 2

    async def test_get_provider_comparison_empty(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /comparison/providers with no data returns zeroed result."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _mock_ch_result([])

        with patch(
            "app.services.cost_comparison_service.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/comparison/providers",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["total_current_cost_cents"] == 0
        assert data["models"] == []


# ---------------------------------------------------------------------------
# test_get_model_comparison
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestModelComparisonEndpoint:
    """Tests for GET /api/v1/comparison/models."""

    async def test_get_model_comparison(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /comparison/models returns per-model comparison."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _mock_ch_result(MOCK_USAGE_ROWS)

        with patch(
            "app.services.cost_comparison_service.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/comparison/models",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert "models" in data
        assert len(data["models"]) == 2

        # Each model should have alternatives
        for model_data in data["models"]:
            assert "current_model" in model_data
            assert "alternatives" in model_data


# ---------------------------------------------------------------------------
# test_what_if_endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestWhatIfEndpoint:
    """Tests for GET /api/v1/comparison/what-if."""

    async def test_what_if_endpoint(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /comparison/what-if returns what-if analysis for target provider."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _mock_ch_result(MOCK_WHAT_IF_ROWS)

        with patch(
            "app.services.cost_comparison_service.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/comparison/what-if?target_provider=anthropic",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["target_provider"] == "anthropic"
        assert "current_total_cents" in data
        assert "hypothetical_total_cents" in data
        assert "savings_cents" in data
        assert "model_mapping" in data
        assert len(data["model_mapping"]) == 2

    async def test_what_if_missing_provider(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /comparison/what-if without target_provider returns 422."""
        response = await client.get(
            "/api/v1/comparison/what-if",
            headers=auth_headers,
        )

        assert response.status_code == 422

    async def test_migration_plan(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /comparison/migration-plan returns ordered migration steps."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _mock_ch_result(MOCK_WHAT_IF_ROWS)

        with patch(
            "app.services.cost_comparison_service.get_clickhouse_client",
            return_value=mock_ch,
        ):
            response = await client.get(
                "/api/v1/comparison/migration-plan?target_provider=google",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["target_provider"] == "google"
        assert "total_savings_cents" in data
        assert "steps" in data
        assert isinstance(data["steps"], list)
