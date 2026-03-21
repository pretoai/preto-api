"""Integration tests for cost allocation API endpoints."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient

from app.services.cost_allocation_service import CostAllocationService


@pytest.mark.asyncio
class TestCostAllocationAPI:
    """Tests for cost allocation API endpoints."""

    async def test_create_cost_center(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Test POST /cost-centers returns 201."""
        payload = {
            "name": "Engineering",
            "description": "Engineering team costs",
            "owner_email": "eng-lead@example.com",
            "mappings": [
                {"match_type": "feature", "match_value": "chat"},
                {"match_type": "environment", "match_value": "production"},
            ],
        }

        with patch(
            "app.api.v1.cost_allocation.CostAllocationService.create_cost_center"
        ) as mock_create:
            mock_center = MagicMock()
            mock_center.id = 1
            mock_center.name = "Engineering"
            mock_create.return_value = mock_center

            response = await client.post(
                "/api/v1/cost-centers",
                headers=auth_headers,
                json=payload,
            )

            assert response.status_code == 201
            data = response.json()
            assert data["id"] == 1
            assert data["name"] == "Engineering"

    async def test_list_cost_centers(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Test GET /cost-centers returns list."""
        with patch(
            "app.api.v1.cost_allocation.CostAllocationService.get_cost_centers"
        ) as mock_list:
            mock_center = MagicMock()
            mock_center.id = 1
            mock_center.name = "Engineering"
            mock_center.description = "Eng team"
            mock_center.owner_email = "eng@example.com"
            mock_center.created_at = MagicMock()
            mock_center.created_at.isoformat.return_value = "2026-03-21T00:00:00+00:00"

            mock_mapping = MagicMock()
            mock_mapping.match_type = "feature"
            mock_mapping.match_value = "chat"
            mock_center.mappings = [mock_mapping]

            mock_list.return_value = [mock_center]

            response = await client.get(
                "/api/v1/cost-centers",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data["cost_centers"]) == 1
            assert data["cost_centers"][0]["name"] == "Engineering"
            assert data["cost_centers"][0]["mappings"][0]["match_type"] == "feature"

    async def test_update_cost_center(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Test PUT /cost-centers/{id} returns updated center."""
        with patch(
            "app.api.v1.cost_allocation.CostAllocationService.update_cost_center"
        ) as mock_update:
            mock_center = MagicMock()
            mock_center.id = 1
            mock_center.name = "Engineering (Updated)"
            mock_update.return_value = mock_center

            response = await client.put(
                "/api/v1/cost-centers/1",
                headers=auth_headers,
                json={"name": "Engineering (Updated)"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["name"] == "Engineering (Updated)"

    async def test_delete_cost_center(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Test DELETE /cost-centers/{id} returns 204."""
        with patch(
            "app.api.v1.cost_allocation.CostAllocationService.delete_cost_center"
        ) as mock_delete:
            mock_delete.return_value = None

            response = await client.delete(
                "/api/v1/cost-centers/1",
                headers=auth_headers,
            )

            assert response.status_code == 204

    async def test_get_allocation_report(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Test GET /cost-centers/report returns allocation data."""
        with patch(
            "app.api.v1.cost_allocation.CostAllocationService.allocate_costs"
        ) as mock_allocate:
            mock_allocate.return_value = {
                "period": "2026-03",
                "total_cost_cents": 5000,
                "allocations": [
                    {
                        "cost_center_id": 1,
                        "cost_center_name": "Engineering",
                        "owner_email": "eng@example.com",
                        "total_cost_cents": 3000,
                        "request_count": 30,
                        "percentage": 60.0,
                    },
                    {
                        "cost_center_id": None,
                        "cost_center_name": "Unassigned",
                        "owner_email": None,
                        "total_cost_cents": 2000,
                        "request_count": 20,
                        "percentage": 40.0,
                    },
                ],
            }

            response = await client.get(
                "/api/v1/cost-centers/report?period=2026-03",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert data["total_cost_cents"] == 5000
            assert len(data["allocations"]) == 2

    async def test_export_chargeback_csv(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Test GET /cost-centers/chargeback/export?format=csv returns CSV."""
        with patch(
            "app.api.v1.cost_allocation.CostAllocationService.generate_chargeback_csv"
        ) as mock_csv:
            mock_csv.return_value = "Cost Center,Owner,Cost (USD),Requests,Percentage\nEngineering,eng@example.com,$30.00,30,60.0%\n"

            response = await client.get(
                "/api/v1/cost-centers/chargeback/export?period=2026-03&format=csv",
                headers=auth_headers,
            )

            assert response.status_code == 200
            assert "text/csv" in response.headers["content-type"]
            assert "Engineering" in response.text
