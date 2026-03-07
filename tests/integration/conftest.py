"""Shared fixtures for integration tests."""

from collections.abc import AsyncGenerator, Generator
from unittest.mock import MagicMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace
from app.core.database import get_db
from app.main import app
from app.models.user import User


@pytest.fixture
async def unauthenticated_client(
    db_session: AsyncSession,
) -> AsyncGenerator[AsyncClient, None]:
    """Async test client with only DB override — auth deps NOT mocked."""

    def override_get_db() -> Generator[AsyncSession, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def workspace():
    """Mutable mock workspace for integration tests."""
    ws = MagicMock()
    ws.id = 1
    ws.name = "Test Workspace"
    ws.plan = "pro"
    ws.is_active = True
    ws.log_prompts_and_completions = True
    return ws


@pytest.fixture
def auth_headers() -> dict:
    """Auth headers — value is irrelevant since auth deps are overridden."""
    return {"Authorization": "Bearer test-token-for-integration-tests"}


@pytest.fixture
async def client(
    db_session: AsyncSession,
    workspace,
) -> AsyncGenerator[AsyncClient, None]:
    """Async test client with auth dependencies fully mocked."""
    mock_user = MagicMock(spec=User)
    mock_user.id = 1
    mock_user.email = "test@example.com"
    mock_user.is_active = True
    mock_user.is_superuser = False
    mock_user.email_verified = True

    mock_member = MagicMock()
    mock_member.role = "owner"
    mock_member.workspace_id = workspace.id
    mock_member.user_id = mock_user.id

    def override_get_db() -> Generator[AsyncSession, None, None]:
        yield db_session

    async def override_get_current_user() -> User:
        return mock_user

    async def override_get_current_workspace():
        return workspace

    async def override_get_current_member():
        return mock_member

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    app.dependency_overrides[get_current_workspace] = override_get_current_workspace
    app.dependency_overrides[get_current_member] = override_get_current_member

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as test_client:
        yield test_client

    app.dependency_overrides.clear()
