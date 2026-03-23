"""
Integration tests for team management endpoints.

TC-TEAM-I-001 through TC-TEAM-I-009.

Uses mocked auth (client fixture from integration/conftest.py) + SQLite DB.
All TeamService calls are patched to avoid DB dependencies.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestTeamEndpoints:
    """Tests for /api/v1/team endpoints."""

    # -----------------------------------------------------------------------
    # TC-TEAM-I-001: GET /team → 200
    # -----------------------------------------------------------------------

    async def test_get_team_members_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-001: GET /team returns 200 with list of members."""
        mock_members = [
            {
                "id": 1,
                "user_id": 1,
                "email": "owner@example.com",
                "name": "Owner User",
                "role": "owner",
                "joined_at": "2024-01-01T00:00:00",
            },
            {
                "id": 2,
                "user_id": 2,
                "email": "member@example.com",
                "name": "Member User",
                "role": "member",
                "joined_at": "2024-02-01T00:00:00",
            },
        ]

        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.get_team_members = AsyncMock(return_value=mock_members)

            response = await client.get(
                "/api/v1/team",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 2
        assert data[0]["email"] == "owner@example.com"
        assert data[0]["role"] == "owner"

    # -----------------------------------------------------------------------
    # TC-TEAM-I-002: PATCH /team/{member_id}/role → 200
    # -----------------------------------------------------------------------

    async def test_update_member_role_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-002: PATCH /team/{member_id}/role returns 200 for admin+."""
        mock_result = {
            "id": 2,
            "user_id": 2,
            "role": "admin",
            "updated": True,
        }

        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.update_member_role = AsyncMock(return_value=mock_result)

            response = await client.patch(
                "/api/v1/team/2/role",
                headers=auth_headers,
                json={"role": "admin"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["role"] == "admin"

    # -----------------------------------------------------------------------
    # TC-TEAM-I-003: PATCH /team/{member_id}/role → 403 for viewer
    # -----------------------------------------------------------------------

    async def test_update_member_role_viewer_forbidden(
        self,
        unauthenticated_client: AsyncClient,
        auth_headers: dict,
        db_session,
    ) -> None:
        """TC-TEAM-I-003: VIEWER role cannot update member roles (403)."""
        from app.api.deps import get_current_member, get_current_user, get_current_workspace
        from app.main import app
        from app.models.user import User

        mock_user = MagicMock(spec=User)
        mock_user.id = 99
        mock_user.email = "viewer@example.com"
        mock_user.is_active = True
        mock_user.email_verified = True

        mock_member = MagicMock()
        mock_member.role = "viewer"
        mock_member.workspace_id = 1
        mock_member.user_id = 99

        mock_workspace = MagicMock()
        mock_workspace.id = 1
        mock_workspace.plan = "pro"

        app.dependency_overrides[get_current_user] = lambda: mock_user
        app.dependency_overrides[get_current_workspace] = lambda: mock_workspace
        app.dependency_overrides[get_current_member] = lambda: mock_member

        try:
            response = await unauthenticated_client.patch(
                "/api/v1/team/2/role",
                headers=auth_headers,
                json={"role": "admin"},
            )
            assert response.status_code == 403
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            app.dependency_overrides.pop(get_current_workspace, None)
            app.dependency_overrides.pop(get_current_member, None)

    # -----------------------------------------------------------------------
    # TC-TEAM-I-004: DELETE /team/{member_id} → 204
    # -----------------------------------------------------------------------

    async def test_remove_member_204(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-004: DELETE /team/{member_id} returns 204 for admin+."""
        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.remove_member = AsyncMock(return_value=None)

            response = await client.delete(
                "/api/v1/team/2",
                headers=auth_headers,
            )

        assert response.status_code == 204

    # -----------------------------------------------------------------------
    # TC-TEAM-I-005: POST /team/invite-link → 201
    # -----------------------------------------------------------------------

    async def test_create_invite_link_201(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-005: POST /team/invite-link returns 201 with link details."""
        mock_link = {
            "id": 1,
            "token": "abc123token",
            "url": "https://app.preto.ai/join/abc123token",
            "role": "member",
            "expires_at": "2025-01-01T00:00:00",
            "max_uses": 10,
            "used_count": 0,
            "is_active": True,
            "created_at": "2024-01-01T00:00:00",
        }

        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.create_invite_link = AsyncMock(return_value=mock_link)

            response = await client.post(
                "/api/v1/team/invite-link",
                headers=auth_headers,
                json={"role": "member", "expires_in_days": 7, "max_uses": 10},
            )

        assert response.status_code == 201
        data = response.json()
        assert data["token"] == "abc123token"
        assert data["url"] == "https://app.preto.ai/join/abc123token"
        assert data["role"] == "member"

    # -----------------------------------------------------------------------
    # TC-TEAM-I-006: GET /team/invite-link → 200
    # -----------------------------------------------------------------------

    async def test_get_invite_link_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-006: GET /team/invite-link returns 200 with current link."""
        mock_link = {
            "id": 1,
            "token": "existingtoken",
            "url": "https://app.preto.ai/join/existingtoken",
            "role": "member",
            "expires_at": None,
            "max_uses": None,
            "used_count": 3,
            "is_active": True,
            "created_at": "2024-01-01T00:00:00",
        }

        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.get_invite_link = AsyncMock(return_value=mock_link)

            response = await client.get(
                "/api/v1/team/invite-link",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["token"] == "existingtoken"
        assert data["used_count"] == 3

    # -----------------------------------------------------------------------
    # TC-TEAM-I-006b: GET /team/invite-link → 200 with null (no active link)
    # -----------------------------------------------------------------------

    async def test_get_invite_link_200_when_none(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """GET /team/invite-link returns 200 with null body when no active link."""
        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.get_invite_link = AsyncMock(return_value=None)

            response = await client.get(
                "/api/v1/team/invite-link",
                headers=auth_headers,
            )

        assert response.status_code == 200
        assert response.json() is None

    # -----------------------------------------------------------------------
    # TC-TEAM-I-007: DELETE /team/invite-link → 204
    # -----------------------------------------------------------------------

    async def test_revoke_invite_link_204(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-007: DELETE /team/invite-link revokes the active link (204)."""
        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.revoke_invite_link = AsyncMock(return_value=None)

            response = await client.delete(
                "/api/v1/team/invite-link",
                headers=auth_headers,
            )

        assert response.status_code == 204

    # -----------------------------------------------------------------------
    # TC-TEAM-I-008: POST /team/transfer-ownership → 200
    # -----------------------------------------------------------------------

    async def test_transfer_ownership_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-008: POST /team/transfer-ownership returns 200 for owner."""
        mock_result = {
            "previous_owner": {"id": 1, "user_id": 1, "role": "admin"},
            "new_owner": {"id": 2, "user_id": 2, "role": "owner"},
        }

        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.transfer_ownership = AsyncMock(return_value=mock_result)

            response = await client.post(
                "/api/v1/team/transfer-ownership",
                headers=auth_headers,
                json={"new_owner_user_id": 2},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["new_owner"]["role"] == "owner"
        assert data["previous_owner"]["role"] == "admin"

    # -----------------------------------------------------------------------
    # TC-TEAM-I-009: POST /team/join/{token} → 200
    # -----------------------------------------------------------------------

    async def test_accept_invite_link_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-TEAM-I-009: POST /team/join/{token} accepts invite and joins workspace."""
        mock_result = {
            "workspace_id": 1,
            "workspace_name": "Test Workspace",
            "role": "member",
            "member_id": 5,
            "message": "Successfully joined workspace!",
        }

        with patch("app.api.v1.team.TeamService") as MockService:
            instance = MockService.return_value
            instance.accept_invite_link = AsyncMock(return_value=mock_result)

            response = await client.post(
                "/api/v1/team/join/abc123token",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["workspace_id"] == 1
        assert data["role"] == "member"
        assert "joined" in data["message"].lower()
