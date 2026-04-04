"""Test health check endpoint."""

import pytest
from httpx import AsyncClient


@pytest.mark.unit
async def test_health_endpoint_exists(async_client: AsyncClient) -> None:
    """Test that health endpoint is accessible."""
    response = await async_client.get("/api/v1/health")
    assert response.status_code == 200


@pytest.mark.unit
async def test_health_response_structure(async_client: AsyncClient) -> None:
    """Test health endpoint response structure."""
    response = await async_client.get("/api/v1/health")
    data = response.json()

    # Check required fields
    assert "status" in data
    assert "timestamp" in data
    assert "services" in data

    # Check services
    services = data["services"]
    assert isinstance(services, dict)

    # Each service should have status
    for _service_name, service_data in services.items():
        assert "status" in service_data
        assert service_data["status"] in ["healthy", "unhealthy"]


@pytest.mark.unit
async def test_root_endpoint(async_client: AsyncClient) -> None:
    """Test root endpoint."""
    response = await async_client.get("/")
    assert response.status_code == 200

    data = response.json()
    assert "name" in data
    assert data["name"] == "Preto API"
    assert "version" in data
