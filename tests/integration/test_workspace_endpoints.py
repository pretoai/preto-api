"""
Integration tests for workspace management endpoints.

TC-WS-I-001 through TC-WS-I-010.

Uses mocked auth (client fixture from integration/conftest.py) + SQLite DB.
WorkspaceService calls are patched to avoid DB dependencies.

Workspace router uses two patterns:
  - /workspaces/current   — uses get_current_workspace dep (workspace in header)
  - /workspaces/{id}      — looks up by ID, verifies user access
"""

import json

import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

WORKSPACE_DICT = {
    "id": 1,
    "name": "Test Workspace",
    "slug": "test-workspace",
    "plan": "pro",
    "timezone": "UTC",
    "monthly_budget": None,
    "log_prompts": True,
    "log_completions": True,
    "is_active": True,
    "deletion_scheduled_at": None,
    "created_at": "2024-01-01T00:00:00",
}

DELETION_DICT = {
    "workspace_id": 1,
    "status": "scheduled",
    "deletion_at": "2024-01-04T00:00:00",
    "grace_period_hours": 72,
    "message": "Workspace scheduled for deletion in 72 hours.",
}

CANCEL_DICT = {
    "workspace_id": 1,
    "status": "active",
    "message": "Workspace deletion cancelled.",
}


@pytest.mark.asyncio
class TestListWorkspaces:
    """Tests for GET /api/v1/workspaces."""

    # -----------------------------------------------------------------------
    # TC-WS-I-001: GET /workspaces → 200
    # -----------------------------------------------------------------------

    async def test_get_workspaces_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-001: GET /workspaces returns 200 with list of workspaces."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.get_user_workspaces = AsyncMock(return_value=[WORKSPACE_DICT])

            response = await client.get(
                "/api/v1/workspaces",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["id"] == 1
        assert data[0]["name"] == "Test Workspace"


@pytest.mark.asyncio
class TestCurrentWorkspaceEndpoints:
    """Tests for /api/v1/workspaces/current endpoints."""

    # -----------------------------------------------------------------------
    # TC-WS-I-002: GET /workspaces/current → 200
    # -----------------------------------------------------------------------

    async def test_get_current_workspace_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-002: GET /workspaces/current returns 200 with workspace details."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.get_workspace = AsyncMock(return_value=WORKSPACE_DICT)

            response = await client.get(
                "/api/v1/workspaces/current",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == 1
        assert data["plan"] == "pro"
        assert data["slug"] == "test-workspace"

    # -----------------------------------------------------------------------
    # TC-WS-I-003: PATCH /workspaces/current → 200
    # -----------------------------------------------------------------------

    async def test_update_current_workspace_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-003: PATCH /workspaces/current updates workspace and returns 200."""
        updated = {**WORKSPACE_DICT, "name": "Updated Workspace", "timezone": "America/New_York"}

        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.update_workspace = AsyncMock(return_value=updated)

            response = await client.patch(
                "/api/v1/workspaces/current",
                headers=auth_headers,
                json={"name": "Updated Workspace", "timezone": "America/New_York"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Workspace"
        assert data["timezone"] == "America/New_York"

    # -----------------------------------------------------------------------
    # TC-WS-I-004: DELETE /workspaces/current → 200 (schedules deletion)
    # -----------------------------------------------------------------------

    async def test_schedule_current_deletion_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-004: DELETE /workspaces/current schedules deletion with confirmation."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.schedule_deletion = AsyncMock(return_value=DELETION_DICT)

            response = await client.request(
                "DELETE",
                "/api/v1/workspaces/current",
                headers={**auth_headers, "content-type": "application/json"},
                content=json.dumps({
                    "confirmation": "Test Workspace",
                    "reason": "Testing deletion flow",
                }),
            )

        assert response.status_code == 200
        data = response.json()
        assert data["workspace_id"] == 1
        assert data["status"] == "scheduled"
        assert data["grace_period_hours"] == 72

    # -----------------------------------------------------------------------
    # TC-WS-I-004b: DELETE /workspaces/current → 400 wrong confirmation
    # -----------------------------------------------------------------------

    async def test_schedule_current_deletion_400_wrong_confirmation(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """DELETE /workspaces/current returns 400 when confirmation doesn't match."""
        response = await client.request(
            "DELETE",
            "/api/v1/workspaces/current",
            headers={**auth_headers, "content-type": "application/json"},
            content=json.dumps({
                "confirmation": "Wrong Name",
                "reason": "Testing",
            }),
        )

        assert response.status_code == 400
        assert "confirmation" in response.json()["detail"].lower()

    # -----------------------------------------------------------------------
    # TC-WS-I-005: POST /workspaces/current/cancel-deletion → 200
    # -----------------------------------------------------------------------

    async def test_cancel_current_deletion_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-005: POST /workspaces/current/cancel-deletion cancels scheduled deletion."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.cancel_deletion = AsyncMock(return_value=CANCEL_DICT)

            response = await client.post(
                "/api/v1/workspaces/current/cancel-deletion",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["workspace_id"] == 1
        assert data["status"] == "active"


@pytest.mark.asyncio
class TestWorkspaceByIdEndpoints:
    """Tests for /api/v1/workspaces/{workspace_id} endpoints."""

    # -----------------------------------------------------------------------
    # TC-WS-I-006: GET /workspaces/{id} → 200
    # -----------------------------------------------------------------------

    async def test_get_workspace_by_id_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-006: GET /workspaces/{id} returns 200 for accessible workspace."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.get_user_workspaces = AsyncMock(return_value=[WORKSPACE_DICT])
            instance.get_workspace = AsyncMock(return_value=WORKSPACE_DICT)

            response = await client.get(
                "/api/v1/workspaces/1",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == 1
        assert data["name"] == "Test Workspace"

    # -----------------------------------------------------------------------
    # TC-WS-I-007: GET /workspaces/{id} → 404 for inaccessible workspace
    # -----------------------------------------------------------------------

    async def test_get_workspace_by_id_404(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-007: GET /workspaces/{id} returns 404 when user has no access."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            # User only has access to workspace id=1, not id=999
            instance.get_user_workspaces = AsyncMock(return_value=[WORKSPACE_DICT])

            response = await client.get(
                "/api/v1/workspaces/999",
                headers=auth_headers,
            )

        assert response.status_code == 404

    # -----------------------------------------------------------------------
    # TC-WS-I-008: PATCH /workspaces/{id} → 200
    # -----------------------------------------------------------------------

    async def test_update_workspace_by_id_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-008: PATCH /workspaces/{id} updates and returns 200."""
        updated = {**WORKSPACE_DICT, "monthly_budget": 5000}

        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.get_user_workspaces = AsyncMock(return_value=[WORKSPACE_DICT])
            instance.update_workspace = AsyncMock(return_value=updated)

            response = await client.patch(
                "/api/v1/workspaces/1",
                headers=auth_headers,
                json={"monthly_budget": 5000},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["monthly_budget"] == 5000

    # -----------------------------------------------------------------------
    # TC-WS-I-009: DELETE /workspaces/{id} → 200 (schedules deletion)
    # -----------------------------------------------------------------------

    async def test_schedule_deletion_by_id_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-009: DELETE /workspaces/{id} schedules deletion with valid confirmation."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.get_user_workspaces = AsyncMock(return_value=[WORKSPACE_DICT])
            instance.get_workspace = AsyncMock(return_value=WORKSPACE_DICT)
            instance.schedule_deletion = AsyncMock(return_value=DELETION_DICT)

            response = await client.request(
                "DELETE",
                "/api/v1/workspaces/1",
                headers={**auth_headers, "content-type": "application/json"},
                content=json.dumps({
                    "confirmation": "Test Workspace",
                    "reason": "No longer needed",
                }),
            )

        assert response.status_code == 200
        data = response.json()
        assert data["workspace_id"] == 1
        assert data["grace_period_hours"] == 72

    # -----------------------------------------------------------------------
    # TC-WS-I-010: POST /workspaces/{id}/cancel-deletion → 200
    # -----------------------------------------------------------------------

    async def test_cancel_deletion_by_id_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-010: POST /workspaces/{id}/cancel-deletion returns 200."""
        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.get_user_workspaces = AsyncMock(return_value=[WORKSPACE_DICT])
            instance.cancel_deletion = AsyncMock(return_value=CANCEL_DICT)

            response = await client.post(
                "/api/v1/workspaces/1/cancel-deletion",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["workspace_id"] == 1
        assert data["status"] == "active"


@pytest.mark.asyncio
class TestCreateWorkspace:
    """Tests for POST /api/v1/workspaces."""

    # -----------------------------------------------------------------------
    # TC-WS-I-011: POST /workspaces → 201
    # -----------------------------------------------------------------------

    async def test_create_workspace_201(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-WS-I-011: POST /workspaces creates a new workspace and returns 201."""
        new_ws = {
            **WORKSPACE_DICT,
            "id": 2,
            "name": "New Workspace",
            "slug": "new-workspace",
        }

        with patch("app.api.v1.workspaces.WorkspaceService") as MockService:
            instance = MockService.return_value
            instance.create_workspace = AsyncMock(return_value=new_ws)

            response = await client.post(
                "/api/v1/workspaces",
                headers=auth_headers,
                json={"name": "New Workspace"},
            )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "New Workspace"
        assert data["id"] == 2
