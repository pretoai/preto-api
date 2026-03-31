"""
Unit tests for the admin pricing endpoints in app/api/v1/pricing_admin.py.

PricingRegistryRepo is fully mocked — no real DB is used.
Auth dependencies are overridden so tests do not need JWT tokens.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.database import get_db as core_get_db
from app.main import app
from app.models.user import User


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


def _make_owner_member() -> MagicMock:
    member = MagicMock()
    member.role = "owner"
    member.workspace_id = 1
    member.user_id = 1
    return member


def _make_plain_member() -> MagicMock:
    member = MagicMock()
    member.role = "member"
    member.workspace_id = 1
    member.user_id = 2
    return member


def _make_workspace() -> MagicMock:
    ws = MagicMock()
    ws.id = 1
    return ws


def _fake_entries() -> list[dict]:
    return [
        {
            "provider": "openai",
            "model_name": "gpt-4o",
            "input_price_per_m": 2.5,
            "output_price_per_m": 10.0,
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
async def owner_client() -> AsyncGenerator[AsyncClient, None]:
    db_mock = AsyncMock()
    owner = _make_owner_member()
    ws = _make_workspace()

    def override_get_db() -> Generator:
        yield db_mock

    async def override_get_current_member() -> MagicMock:
        return owner

    async def override_get_current_workspace() -> MagicMock:
        return ws

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_member] = override_get_current_member
    app.dependency_overrides[get_current_workspace] = override_get_current_workspace

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client

    app.dependency_overrides.clear()


@pytest.fixture
async def member_client() -> AsyncGenerator[AsyncClient, None]:
    db_mock = AsyncMock()
    plain_member = _make_plain_member()
    ws = _make_workspace()

    def override_get_db() -> Generator:
        yield db_mock

    async def override_get_current_member() -> MagicMock:
        return plain_member

    async def override_get_current_workspace() -> MagicMock:
        return ws

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_member] = override_get_current_member
    app.dependency_overrides[get_current_workspace] = override_get_current_workspace

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Registry browse
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_list_registry_requires_owner(member_client: AsyncClient):
    """Non-owner role → 403 Forbidden."""
    with patch("app.api.v1.pricing_admin.PricingRegistryRepo"):
        response = await member_client.get("/api/v1/admin/pricing/registry")
    assert response.status_code == 403


@pytest.mark.unit
@pytest.mark.asyncio
async def test_list_registry_returns_entries(owner_client: AsyncClient):
    with patch("app.api.v1.pricing_admin.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_all_effective = AsyncMock(return_value=_fake_entries())

        response = await owner_client.get("/api/v1/admin/pricing/registry")

    assert response.status_code == 200
    entries = response.json()
    assert isinstance(entries, list)
    assert any(e["model_name"] == "gpt-4o" for e in entries)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_list_registry_provider_filter(owner_client: AsyncClient):
    """Only entries matching the ?provider= param are returned."""
    all_entries = [
        {**_fake_entries()[0], "provider": "openai", "model_name": "gpt-4o"},
        {**_fake_entries()[0], "provider": "anthropic", "model_name": "claude-opus"},
    ]
    with patch("app.api.v1.pricing_admin.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.get_all_effective = AsyncMock(return_value=all_entries)

        response = await owner_client.get("/api/v1/admin/pricing/registry?provider=anthropic")

    assert response.status_code == 200
    entries = response.json()
    assert all(e["provider"] == "anthropic" for e in entries)


# ---------------------------------------------------------------------------
# Override CRUD
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_override_returns_201(owner_client: AsyncClient):
    now = datetime.now(UTC)
    fake_override = MagicMock()
    fake_override.id = 1
    fake_override.provider = "openai"
    fake_override.model_name = "gpt-4o"
    fake_override.input_price_per_m = 1.0
    fake_override.output_price_per_m = None
    fake_override.char_price_per_m = None
    fake_override.context_window = None
    fake_override.max_output_tokens = None
    fake_override.notes = None
    fake_override.created_by = None
    fake_override.is_active = True
    fake_override.created_at = now
    fake_override.updated_at = now

    with patch("app.api.v1.pricing_admin.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.create_override = AsyncMock(return_value=fake_override)

        payload = {"provider": "openai", "model_name": "gpt-4o", "input_price_per_m": 1.0}
        response = await owner_client.post("/api/v1/admin/pricing/overrides", json=payload)

    assert response.status_code == 201
    assert response.json()["input_price_per_m"] == 1.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_override_requires_at_least_one_price_field(owner_client: AsyncClient):
    """Pydantic validation: override with no pricing fields → 422."""
    payload = {"provider": "openai", "model_name": "gpt-4o"}
    with patch("app.api.v1.pricing_admin.PricingRegistryRepo"):
        response = await owner_client.post("/api/v1/admin/pricing/overrides", json=payload)

    assert response.status_code == 422


@pytest.mark.unit
@pytest.mark.asyncio
async def test_list_overrides_shows_active_only(owner_client: AsyncClient):
    now = datetime.now(UTC)
    active_override = MagicMock()
    active_override.id = 10
    active_override.provider = "openai"
    active_override.model_name = "gpt-4o"
    active_override.input_price_per_m = 0.5
    active_override.output_price_per_m = None
    active_override.char_price_per_m = None
    active_override.context_window = None
    active_override.max_output_tokens = None
    active_override.notes = None
    active_override.created_by = None
    active_override.is_active = True
    active_override.created_at = now
    active_override.updated_at = now

    with patch("app.api.v1.pricing_admin.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.list_overrides = AsyncMock(return_value=[active_override])

        response = await owner_client.get("/api/v1/admin/pricing/overrides")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == 10


@pytest.mark.unit
@pytest.mark.asyncio
async def test_delete_override_success(owner_client: AsyncClient):
    with patch("app.api.v1.pricing_admin.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.deactivate_override = AsyncMock(return_value=True)

        response = await owner_client.delete("/api/v1/admin/pricing/overrides/1")

    assert response.status_code == 204


@pytest.mark.unit
@pytest.mark.asyncio
async def test_delete_nonexistent_override_returns_404(owner_client: AsyncClient):
    with patch("app.api.v1.pricing_admin.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.deactivate_override = AsyncMock(return_value=False)

        response = await owner_client.delete("/api/v1/admin/pricing/overrides/99999")

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Sync log
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_list_sync_logs_empty(owner_client: AsyncClient):
    with patch("app.api.v1.pricing_admin.PricingRegistryRepo") as MockRepo:
        instance = MockRepo.return_value
        instance.list_sync_logs = AsyncMock(return_value=[])

        response = await owner_client.get("/api/v1/admin/pricing/sync-logs")

    assert response.status_code == 200
    assert response.json() == []


# ---------------------------------------------------------------------------
# Manual sync trigger
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_trigger_sync_returns_202(owner_client: AsyncClient):
    mock_task = MagicMock()
    mock_task.id = "celery-task-id-abc"

    mock_celery_task = MagicMock()
    mock_celery_task.delay = MagicMock(return_value=mock_task)

    # Task is imported inside the route function, so patch at the source module
    with patch("app.workers.pricing_tasks.sync_litellm_pricing_task", mock_celery_task):
        response = await owner_client.post("/api/v1/admin/pricing/sync")

    assert response.status_code == 202
    data = response.json()
    assert "task_id" in data
