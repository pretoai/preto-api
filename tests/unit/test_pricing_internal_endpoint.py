"""
Unit tests for GET /internal/pricing-registry.

Mocks PricingRegistryRepo to avoid any real DB calls — the test engine uses
SQLite which doesn't support the JSONB column on ModelPricingRegistry.
These tests focus on HTTP behaviour: status codes, ETag header, 304 logic.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.main import app


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _fake_entries(
    model_name: str = "gpt-4o",
    provider: str = "openai",
    input_price: float = 2.5,
    output_price: float = 10.0,
) -> list[dict]:
    return [
        {
            "provider": provider,
            "model_name": model_name,
            "input_price_per_m": input_price,
            "output_price_per_m": output_price,
            "char_price_per_m": None,
            "context_window": 128000,
            "max_output_tokens": 4096,
            "supports_function_calling": True,
            "supports_vision": False,
            "supports_streaming": True,
            "supports_response_schema": False,
            "supports_reasoning": False,
            "supports_prompt_caching": False,
            "overridden": False,
            "updated_at": datetime.now(UTC),
        }
    ]


@pytest.fixture
async def internal_client() -> AsyncGenerator[AsyncClient, None]:
    """Client with a no-op DB override (real DB not needed — repo is mocked)."""
    db_mock = AsyncMock()

    def override_get_db() -> Generator:
        yield db_mock

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_registry_200_with_entries(internal_client: AsyncClient):
    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value="abc123")
        instance.get_all_effective = AsyncMock(return_value=_fake_entries())

        response = await internal_client.get("/internal/pricing-registry")

    assert response.status_code == 200
    data = response.json()
    assert len(data["entries"]) == 1
    assert data["entries"][0]["model_name"] == "gpt-4o"
    assert data["total_count"] == 1


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_registry_200_empty(internal_client: AsyncClient):
    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value="empty")
        instance.get_all_effective = AsyncMock(return_value=[])

        response = await internal_client.get("/internal/pricing-registry")

    assert response.status_code == 200
    data = response.json()
    assert data["entries"] == []
    assert data["total_count"] == 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_etag_header_present(internal_client: AsyncClient):
    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value="deadbeef")
        instance.get_all_effective = AsyncMock(return_value=_fake_entries())

        response = await internal_client.get("/internal/pricing-registry")

    assert response.status_code == 200
    etag = response.headers.get("etag", "")
    assert "deadbeef" in etag


@pytest.mark.unit
@pytest.mark.asyncio
async def test_304_when_etag_matches(internal_client: AsyncClient):
    """If-None-Match matching current ETag → 304 Not Modified."""
    current_etag = "deadbeef1234"

    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value=current_etag)
        instance.get_all_effective = AsyncMock(return_value=_fake_entries())

        # Send the bare ETag (no quotes)
        response = await internal_client.get(
            "/internal/pricing-registry",
            headers={"If-None-Match": current_etag},
        )

    assert response.status_code == 304


@pytest.mark.unit
@pytest.mark.asyncio
async def test_304_with_quoted_etag(internal_client: AsyncClient):
    """RFC 7232 quoted ETag in If-None-Match should also match."""
    current_etag = "deadbeef1234"

    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value=current_etag)
        instance.get_all_effective = AsyncMock(return_value=_fake_entries())

        response = await internal_client.get(
            "/internal/pricing-registry",
            headers={"If-None-Match": f'"{current_etag}"'},
        )

    assert response.status_code == 304


@pytest.mark.unit
@pytest.mark.asyncio
async def test_200_when_etag_differs(internal_client: AsyncClient):
    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value="current-etag")
        instance.get_all_effective = AsyncMock(return_value=_fake_entries())

        response = await internal_client.get(
            "/internal/pricing-registry",
            headers={"If-None-Match": "stale-etag"},
        )

    assert response.status_code == 200


@pytest.mark.unit
@pytest.mark.asyncio
async def test_no_auth_required(internal_client: AsyncClient):
    """Internal endpoint must be accessible without Authorization header."""
    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value="empty")
        instance.get_all_effective = AsyncMock(return_value=[])

        # No Authorization header
        response = await internal_client.get("/internal/pricing-registry")

    assert response.status_code not in (401, 403)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_response_includes_provider_defaults(internal_client: AsyncClient):
    """The payload must contain provider_defaults and global_default."""
    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_etag = AsyncMock(return_value="abc")
        instance.get_all_effective = AsyncMock(return_value=[])

        response = await internal_client.get("/internal/pricing-registry")

    assert response.status_code == 200
    data = response.json()
    assert "provider_defaults" in data
    assert "global_default" in data
    assert "openai" in data["provider_defaults"]
    assert data["provider_defaults"]["openai"]["input_price_per_m"] > 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_stats_endpoint_returns_counts(internal_client: AsyncClient):
    with patch("app.api.v1.internal.pricing_registry.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_all_effective = AsyncMock(return_value=_fake_entries())
        instance.list_overrides = AsyncMock(return_value=[])
        instance.get_last_sync = AsyncMock(return_value=None)

        response = await internal_client.get("/internal/pricing-registry/stats")

    assert response.status_code == 200
    data = response.json()
    assert "total_models" in data
    assert "active_overrides" in data
    assert data["total_models"] >= 1
