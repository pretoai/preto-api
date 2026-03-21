"""Shared fixtures for integration tests."""

from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace
from app.core.database import get_db
from app.main import app
from app.models.user import User


@pytest.fixture(autouse=True)
def mock_redis():
    """Auto-use fixture that patches Redis client for all integration tests.

    Prevents connection attempts to a real Redis instance. Returns None for
    all cache gets (cache miss), causing ClickHouse fallback path to be used.
    """
    mock_r = AsyncMock()
    mock_r.get.return_value = None  # cache miss
    mock_r.setex.return_value = True
    mock_r.set.return_value = True
    mock_r.delete.return_value = 1
    mock_r.exists.return_value = 0
    mock_r.incr.return_value = 1
    mock_r.expire.return_value = True
    mock_r.ttl.return_value = -2

    get_redis_mock = AsyncMock(return_value=mock_r)
    with patch("app.core.redis.get_redis", new=get_redis_mock), \
         patch("app.api.middleware.rate_limit.get_redis", new=get_redis_mock), \
         patch("app.services.onboarding_service.get_redis", new=get_redis_mock), \
         patch("app.api.v1.settings.get_redis", new=get_redis_mock):
        yield mock_r


@pytest.fixture(autouse=True)
def mock_clickhouse():
    """Auto-use fixture that patches ClickHouse client for all integration tests.

    Prevents connection attempts to a real ClickHouse instance during tests.
    Returns empty results by default (simulating no LLM requests made yet).
    """
    mock_ch = MagicMock()
    mock_result = MagicMock()
    mock_result.row_count = 0
    mock_result.first_row = [0]
    mock_result.result_rows = []
    mock_ch.query.return_value = mock_result
    mock_ch.command.return_value = None

    with patch("app.core.clickhouse.get_clickhouse_client", return_value=mock_ch):
        yield mock_ch


@pytest.fixture(autouse=True)
def mock_email_service():
    """Auto-use fixture that patches EmailService.send for all integration tests.

    Prevents SMTP connection attempts during tests. Applied automatically to
    every test in the integration/ directory.
    """
    with patch("app.services.email_service.EmailService.send_verification_email", new_callable=AsyncMock) as mock_verify, \
         patch("app.services.email_service.EmailService.send_password_reset_email", new_callable=AsyncMock) as mock_reset, \
         patch("app.services.email_service.EmailService.send_invite_email", new_callable=AsyncMock) as mock_invite, \
         patch("app.services.email_service.EmailService.send_welcome_email", new_callable=AsyncMock) as mock_welcome, \
         patch("app.services.email_service.EmailService.send_contact_request_email", new_callable=AsyncMock) as mock_contact, \
         patch("app.services.email_service.EmailService.send_email", new_callable=AsyncMock) as mock_send:
        mock_verify.return_value = True
        mock_reset.return_value = True
        mock_invite.return_value = True
        mock_welcome.return_value = True
        mock_contact.return_value = True
        mock_send.return_value = True
        yield {
            "verify": mock_verify,
            "reset": mock_reset,
            "invite": mock_invite,
            "welcome": mock_welcome,
            "contact": mock_contact,
            "send": mock_send,
        }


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
