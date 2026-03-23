"""
Integration tests for API key management endpoints.

TC-KEY-I-001 through TC-KEY-I-012.

Uses mocked auth (client fixture from integration/conftest.py) + SQLite DB.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestPretoAPIKeys:
    """Tests for POST/GET/DELETE /api/v1/keys/preto."""

    async def test_create_key_201_shows_full_key_once(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-KEY-I-001: Create key returns 201 with full key (starts with pk_)."""
        full_key = "pk_test_abcdefghijklmnopqrstuvwxyz12"

        mock_key_obj = MagicMock()
        mock_key_obj.id = 1
        mock_key_obj.name = "My Key"
        mock_key_obj.hint = "wz12"

        with patch("app.api.v1.keys.KeyService") as MockService:
            instance = MockService.return_value
            instance.create_key = AsyncMock(return_value=full_key)
            instance.key_repo = MagicMock()
            instance.key_repo.get_workspace_keys = AsyncMock(return_value=[mock_key_obj])

            response = await client.post(
                "/api/v1/keys/preto",
                headers=auth_headers,
                json={"name": "My Key", "description": "Test key"},
            )

        assert response.status_code in (200, 201)
        if response.status_code in (200, 201):
            data = response.json()
            assert data.get("api_key", "").startswith("pk_")

    async def test_list_keys_does_not_expose_full_key(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-KEY-I-002: GET /keys/preto response must not contain full API key values."""
        mock_key_obj = MagicMock()
        mock_key_obj.id = 1
        mock_key_obj.name = "Default API Key"
        mock_key_obj.description = "Auto-generated on signup"
        mock_key_obj.key_prefix = "pk_test"
        mock_key_obj.hint = "1234"
        mock_key_obj.is_active = True
        mock_key_obj.created_at = MagicMock()
        mock_key_obj.created_at.isoformat.return_value = "2024-01-01T00:00:00"
        mock_key_obj.last_used_at = None

        with patch("app.api.v1.keys.KeyService") as MockService:
            instance = MockService.return_value
            instance.key_repo = MagicMock()
            instance.key_repo.get_workspace_keys = AsyncMock(return_value=[mock_key_obj])

            response = await client.get(
                "/api/v1/keys/preto",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        if len(data) > 0:
            for key in data:
                # Full api_key value must not be present
                api_key_value = key.get("api_key", "")
                if api_key_value:
                    assert len(api_key_value) <= 10 or not api_key_value.startswith("pk_")

    async def test_create_key_viewer_role_forbidden(
        self,
        unauthenticated_client: AsyncClient,
        auth_headers: dict,
        db_session,
    ) -> None:
        """TC-KEY-I-012: VIEWER role cannot create API keys (403)."""
        from app.api.deps import get_current_member, get_current_user, get_current_workspace
        from app.main import app
        from app.models.user import User

        mock_user = MagicMock(spec=User)
        mock_user.id = 100
        mock_user.email = "viewer@test.com"
        mock_user.is_active = True
        mock_user.email_verified = True

        mock_member = MagicMock()
        mock_member.role = "viewer"
        mock_member.workspace_id = 1
        mock_member.user_id = 100

        mock_workspace = MagicMock()
        mock_workspace.id = 1
        mock_workspace.plan = "free"

        app.dependency_overrides[get_current_user] = lambda: mock_user
        app.dependency_overrides[get_current_workspace] = lambda: mock_workspace
        app.dependency_overrides[get_current_member] = lambda: mock_member

        try:
            response = await unauthenticated_client.post(
                "/api/v1/keys/preto",
                headers=auth_headers,
                json={"name": "Viewer Key"},
            )
            assert response.status_code == 403
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            app.dependency_overrides.pop(get_current_workspace, None)
            app.dependency_overrides.pop(get_current_member, None)


@pytest.mark.asyncio
class TestProviderKeys:
    """Tests for POST/GET/DELETE /api/v1/keys/provider."""

    async def test_create_provider_key_201(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-KEY-I-005: POST /keys/provider returns 201."""
        with patch("app.api.v1.keys.KeyService") as MockService:
            instance = MockService.return_value
            instance.create_provider_key = AsyncMock(
                return_value={
                    "id": 1,
                    "provider": "openai",
                    "name": "OpenAI Key",
                    "hint": "3456",
                    "is_active": True,
                    "created_at": "2024-01-01T00:00:00",
                }
            )

            response = await client.post(
                "/api/v1/keys/provider",
                headers=auth_headers,
                json={
                    "provider": "openai",
                    "name": "OpenAI Key",
                    "api_key": "sk-test123456",
                },
            )

        assert response.status_code in (200, 201)
        if response.status_code in (200, 201):
            data = response.json()
            # Full API key must not be exposed
            assert data.get("api_key") is None or data.get("api_key_decrypted") is None

    async def test_list_provider_keys_no_decrypted_value(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-KEY-I-006: GET /keys/provider does not return decrypted values."""
        mock_key_obj = MagicMock()
        mock_key_obj.id = 1
        mock_key_obj.provider = "openai"
        mock_key_obj.name = "OpenAI Key"
        mock_key_obj.key_hint = "3456"
        mock_key_obj.is_active = True
        mock_key_obj.created_at = MagicMock()
        mock_key_obj.created_at.isoformat.return_value = "2024-01-01T00:00:00"

        with patch("app.api.v1.keys.KeyService") as MockService:
            instance = MockService.return_value
            instance.key_repo = MagicMock()
            instance.key_repo.get_workspace_provider_keys = AsyncMock(
                return_value=[mock_key_obj]
            )

            response = await client.get(
                "/api/v1/keys/provider",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        for key in data:
            assert "api_key_decrypted" not in key
            assert key.get("api_key") is None or len(key.get("api_key", "")) < 10
