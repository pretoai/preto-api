"""Integration tests for notification endpoints (Gap #4 CRITICAL)."""

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestNotificationsAPI:
    """Tests for notification API endpoints (Gap #4)."""

    async def test_get_unread_count(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test GET /notifications/unread-count returns badge count."""
        with patch(
            "app.services.notification_service.NotificationService.get_unread_count"
        ) as mock_count:
            mock_count.return_value = 3

            response = await client.get(
                "/api/v1/notifications/unread-count",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert data["unread_count"] == 3

    async def test_get_recent_notifications(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test GET /notifications/recent returns dropdown notifications."""
        with patch(
            "app.services.notification_service.NotificationService.get_recent_notifications"
        ) as mock_recent, patch(
            "app.services.notification_service.NotificationService.get_unread_count"
        ) as mock_count:
            mock_recent.return_value = [
                {
                    "id": 1,
                    "type": "budget_threshold",
                    "severity": "critical",
                    "title": "Budget exceeded",
                    "message": "Your budget has been exceeded",
                    "acknowledged": False,
                    "created_at": datetime.now(UTC).isoformat(),
                },
                {
                    "id": 2,
                    "type": "daily_summary",
                    "severity": "info",
                    "title": "Daily summary",
                    "message": "Your daily summary",
                    "acknowledged": True,
                    "created_at": datetime.now(UTC).isoformat(),
                },
            ]
            mock_count.return_value = 1

            response = await client.get(
                "/api/v1/notifications/recent?limit=5",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data["notifications"]) == 2
            assert data["unread_count"] == 1
            assert data["notifications"][0]["id"] == 1
            assert data["notifications"][0]["acknowledged"] is False

    async def test_acknowledge_notification(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test POST /notifications/{id}/acknowledge marks as read."""
        with patch(
            "app.services.notification_service.NotificationService.acknowledge_notification"
        ) as mock_ack:
            now = datetime.now(UTC)
            mock_ack.return_value = {
                "id": 1,
                "acknowledged": True,
                "acknowledged_at": now.isoformat(),
            }

            response = await client.post(
                "/api/v1/notifications/1/acknowledge",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert data["id"] == 1
            assert data["acknowledged"] is True
            assert data["acknowledged_at"] is not None

    async def test_acknowledge_all_notifications(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test POST /notifications/acknowledge-all marks all as read."""
        with patch(
            "app.services.notification_service.NotificationService.acknowledge_all_notifications"
        ) as mock_ack_all:
            mock_ack_all.return_value = 5

            response = await client.post(
                "/api/v1/notifications/acknowledge-all",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert data["count"] == 5

    async def test_notifications_require_permissions(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """Test notifications endpoints require authentication."""
        # Without auth — HTTPBearer returns 403 when no Authorization header
        response = await unauthenticated_client.get("/api/v1/notifications/unread-count")
        assert response.status_code == 401

        response = await unauthenticated_client.get("/api/v1/notifications/recent")
        assert response.status_code == 401

        response = await unauthenticated_client.post("/api/v1/notifications/1/acknowledge")
        assert response.status_code == 401
