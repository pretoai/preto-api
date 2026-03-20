"""Integration tests for settings endpoints.

Covers:
- GET /api/v1/settings/privacy
- PATCH /api/v1/settings/privacy
- GET /api/v1/settings/general
- PATCH /api/v1/settings/general
- POST /api/v1/settings/privacy/export-all
- GET /api/v1/settings/budget
- PUT /api/v1/settings/budget
- Auth enforcement
- Viewer role permission enforcement
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestSettingsPrivacyEndpoints:
    """Tests for privacy settings endpoints."""

    async def test_get_privacy_settings_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /settings/privacy returns 200 with current log_prompts/log_completions."""
        workspace.log_prompts = True
        workspace.log_completions = True

        response = await client.get("/api/v1/settings/privacy", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert "log_prompts" in data
        assert "log_completions" in data
        assert data["log_prompts"] is True
        assert data["log_completions"] is True

    async def test_get_privacy_settings_reflects_workspace_values(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /settings/privacy reflects the actual workspace attribute values."""
        workspace.log_prompts = False
        workspace.log_completions = True

        response = await client.get("/api/v1/settings/privacy", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["log_prompts"] is False
        assert data["log_completions"] is True

    async def test_update_privacy_settings_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """PATCH /settings/privacy updates privacy settings and returns 200."""
        workspace.log_prompts = True
        workspace.log_completions = True

        with patch("app.api.v1.settings.SettingsService") as MockService:
            instance = MockService.return_value
            instance.update_privacy_settings = AsyncMock(
                return_value={
                    "log_prompts": False,
                    "log_completions": True,
                    "deletion_queued": True,
                    "message": "Existing prompts/completions will be deleted within 24 hours",
                }
            )

            response = await client.patch(
                "/api/v1/settings/privacy",
                json={"log_prompts": False, "log_completions": True},
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["log_prompts"] is False
        assert data["log_completions"] is True
        assert data["deletion_queued"] is True

    async def test_update_privacy_settings_no_deletion_queued(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """PATCH /settings/privacy with no change returns deletion_queued=False."""
        workspace.log_prompts = True
        workspace.log_completions = True

        with patch("app.api.v1.settings.SettingsService") as MockService:
            instance = MockService.return_value
            instance.update_privacy_settings = AsyncMock(
                return_value={
                    "log_prompts": True,
                    "log_completions": True,
                    "deletion_queued": False,
                    "message": None,
                }
            )

            response = await client.patch(
                "/api/v1/settings/privacy",
                json={"log_prompts": True, "log_completions": True},
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["deletion_queued"] is False
        assert data["message"] is None

    async def test_export_all_data_202(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """POST /settings/privacy/export-all returns 202 Accepted with export metadata."""
        with patch("app.api.v1.settings.SettingsService") as MockService:
            instance = MockService.return_value
            instance.export_all_data = AsyncMock(
                return_value={
                    "export_id": "export_1_1700000000",
                    "status": "queued",
                    "message": "Your data export has been queued. You will receive an email with a download link within 1 hour.",
                    "requested_by": 1,
                    "requested_at": "2024-01-15T10:00:00+00:00",
                }
            )

            response = await client.post(
                "/api/v1/settings/privacy/export-all",
                json={"format": "json"},
                headers=auth_headers,
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "queued"
        assert "export_id" in data
        assert "message" in data
        assert data["requested_by"] == 1


@pytest.mark.asyncio
class TestSettingsGeneralEndpoints:
    """Tests for general settings endpoints."""

    async def test_get_general_settings_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /settings/general returns 200 with timezone and monthly_budget."""
        workspace.timezone = "America/New_York"
        workspace.monthly_budget = 5000

        response = await client.get("/api/v1/settings/general", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["timezone"] == "America/New_York"
        assert data["monthly_budget"] == 5000

    async def test_get_general_settings_null_budget(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /settings/general returns None for monthly_budget when unset."""
        workspace.timezone = "UTC"
        workspace.monthly_budget = None

        response = await client.get("/api/v1/settings/general", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["timezone"] == "UTC"
        assert data["monthly_budget"] is None

    async def test_update_general_settings_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """PATCH /settings/general updates timezone and monthly_budget, returns 200."""
        with patch("app.api.v1.settings.SettingsService") as MockService:
            instance = MockService.return_value
            instance.update_general_settings = AsyncMock(
                return_value={
                    "timezone": "Europe/London",
                    "monthly_budget": 10000,
                }
            )

            response = await client.patch(
                "/api/v1/settings/general",
                json={"timezone": "Europe/London", "monthly_budget": 10000},
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["timezone"] == "Europe/London"
        assert data["monthly_budget"] == 10000

    async def test_update_general_settings_partial(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """PATCH /settings/general with partial payload (only timezone) returns 200."""
        with patch("app.api.v1.settings.SettingsService") as MockService:
            instance = MockService.return_value
            instance.update_general_settings = AsyncMock(
                return_value={
                    "timezone": "Asia/Kolkata",
                    "monthly_budget": None,
                }
            )

            response = await client.patch(
                "/api/v1/settings/general",
                json={"timezone": "Asia/Kolkata"},
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["timezone"] == "Asia/Kolkata"


@pytest.mark.asyncio
class TestSettingsBudgetEndpoints:
    """Tests for budget enforcement settings endpoints."""

    async def test_get_budget_settings_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
        mock_redis,
    ):
        """GET /settings/budget returns 200 with enforcement mode and current spend."""
        workspace.budget_enforcement_mode = "soft"
        workspace.monthly_spend_cap = 100.0
        # mock_redis.get returns None by default (autouse fixture) → 0.0 spend

        response = await client.get("/api/v1/settings/budget", headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data["enforcement_mode"] == "soft"
        assert data["monthly_spend_cap"] == 100.0
        assert "current_month_spend_usd" in data
        assert data["current_month_spend_usd"] == 0.0

    async def test_update_budget_settings_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
        mock_redis,
    ):
        """PUT /settings/budget updates enforcement mode and cap, returns 200."""
        workspace.budget_enforcement_mode = "none"
        workspace.monthly_spend_cap = None

        response = await client.put(
            "/api/v1/settings/budget",
            json={"enforcement_mode": "hard", "monthly_spend_cap": 50.0},
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["enforcement_mode"] == "hard"
        assert data["monthly_spend_cap"] == 50.0
        assert "current_month_spend_usd" in data

    async def test_update_budget_settings_none_cap(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
        mock_redis,
    ):
        """PUT /settings/budget with no spend cap sets monthly_spend_cap to None."""
        workspace.budget_enforcement_mode = "hard"
        workspace.monthly_spend_cap = 200.0

        response = await client.put(
            "/api/v1/settings/budget",
            json={"enforcement_mode": "none"},
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["enforcement_mode"] == "none"


@pytest.mark.asyncio
class TestSettingsAuthEnforcement:
    """Tests for auth enforcement on settings endpoints."""

    async def test_get_privacy_settings_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /settings/privacy without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/settings/privacy")

        assert response.status_code in (401, 403)

    async def test_get_general_settings_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /settings/general without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/settings/general")

        assert response.status_code in (401, 403)

    async def test_update_privacy_settings_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """PATCH /settings/privacy without auth returns 401 or 403."""
        response = await unauthenticated_client.patch(
            "/api/v1/settings/privacy",
            json={"log_prompts": False},
        )

        assert response.status_code in (401, 403)

    async def test_get_budget_settings_requires_auth(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """GET /settings/budget without auth returns 401 or 403."""
        response = await unauthenticated_client.get("/api/v1/settings/budget")

        assert response.status_code in (401, 403)

    async def test_viewer_cannot_update_privacy_settings(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """PATCH /settings/privacy with viewer role returns 403."""
        from app.api.deps import get_current_member
        from app.main import app

        viewer_member = MagicMock()
        viewer_member.role = "viewer"
        viewer_member.workspace_id = 1
        viewer_member.user_id = 1

        async def override_viewer():
            return viewer_member

        original = app.dependency_overrides.get(get_current_member)
        app.dependency_overrides[get_current_member] = override_viewer

        try:
            response = await client.patch(
                "/api/v1/settings/privacy",
                json={"log_prompts": False},
                headers=auth_headers,
            )
            assert response.status_code == 403
        finally:
            if original is not None:
                app.dependency_overrides[get_current_member] = original
            else:
                app.dependency_overrides.pop(get_current_member, None)

    async def test_viewer_cannot_update_general_settings(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """PATCH /settings/general with viewer role returns 403."""
        from app.api.deps import get_current_member
        from app.main import app

        viewer_member = MagicMock()
        viewer_member.role = "viewer"
        viewer_member.workspace_id = 1
        viewer_member.user_id = 1

        async def override_viewer():
            return viewer_member

        original = app.dependency_overrides.get(get_current_member)
        app.dependency_overrides[get_current_member] = override_viewer

        try:
            response = await client.patch(
                "/api/v1/settings/general",
                json={"timezone": "UTC"},
                headers=auth_headers,
            )
            assert response.status_code == 403
        finally:
            if original is not None:
                app.dependency_overrides[get_current_member] = original
            else:
                app.dependency_overrides.pop(get_current_member, None)

    async def test_viewer_can_read_privacy_settings(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /settings/privacy with viewer role returns 200 (read is allowed)."""
        from app.api.deps import get_current_member
        from app.main import app

        workspace.log_prompts = True
        workspace.log_completions = True

        viewer_member = MagicMock()
        viewer_member.role = "viewer"
        viewer_member.workspace_id = 1
        viewer_member.user_id = 1

        async def override_viewer():
            return viewer_member

        original = app.dependency_overrides.get(get_current_member)
        app.dependency_overrides[get_current_member] = override_viewer

        try:
            response = await client.get("/api/v1/settings/privacy", headers=auth_headers)
            assert response.status_code == 200
        finally:
            if original is not None:
                app.dependency_overrides[get_current_member] = original
            else:
                app.dependency_overrides.pop(get_current_member, None)
