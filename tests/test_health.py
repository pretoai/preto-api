"""Test health check endpoint."""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.unit
def test_health_endpoint_exists(client: TestClient) -> None:
    """Test that health endpoint is accessible."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200


@pytest.mark.unit
def test_health_response_structure(client: TestClient) -> None:
    """Test health endpoint response structure."""
    response = client.get("/api/v1/health")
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
def test_root_endpoint(client: TestClient) -> None:
    """Test root endpoint."""
    response = client.get("/")
    assert response.status_code == 200

    data = response.json()
    assert "name" in data
    assert data["name"] == "Preto API"
    assert "version" in data
