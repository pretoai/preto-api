"""Unit tests for notification service (Gap #4 CRITICAL)."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.notification_service import NotificationService


@pytest.fixture
def notification_service(db_session):
    """Create notification service instance."""
    return NotificationService(db_session)


@pytest.fixture
def mock_alert_repo():
    """Mock alert repository."""
    return MagicMock()


class TestNotificationService:
    """Tests for notification service (Gap #4)."""

    async def test_get_unread_count(self, notification_service, mock_alert_repo):
        """Test get unread notification count."""
        notification_service.alert_repo = mock_alert_repo
        mock_alert_repo.get_unacknowledged_count = AsyncMock(return_value=5)

        count = await notification_service.get_unread_count(workspace_id=1)

        assert count == 5
        mock_alert_repo.get_unacknowledged_count.assert_called_once_with(1)

    async def test_get_recent_notifications(self, notification_service, mock_alert_repo):
        """Test get recent notifications for bell dropdown."""
        notification_service.alert_repo = mock_alert_repo

        mock_events = [
            MagicMock(
                id=1,
                type="budget_threshold",
                severity="critical",
                title="Budget exceeded",
                message="Your budget has been exceeded",
                acknowledged=False,
                created_at=datetime.now(timezone.utc),
            ),
            MagicMock(
                id=2,
                type="daily_summary",
                severity="info",
                title="Daily summary",
                message="Your daily summary",
                acknowledged=True,
                created_at=datetime.now(timezone.utc),
            ),
        ]

        mock_alert_repo.get_recent_events = AsyncMock(return_value=mock_events)

        notifications = await notification_service.get_recent_notifications(
            workspace_id=1,
            limit=5,
        )

        assert len(notifications) == 2
        assert notifications[0]["id"] == 1
        assert notifications[0]["acknowledged"] is False
        assert notifications[1]["id"] == 2
        assert notifications[1]["acknowledged"] is True
        mock_alert_repo.get_recent_events.assert_called_once_with(1, 5)

    async def test_acknowledge_notification(self, notification_service, mock_alert_repo):
        """Test mark notification as read."""
        notification_service.alert_repo = mock_alert_repo

        mock_event = MagicMock(
            id=1,
            acknowledged=False,
            acknowledged_at=None,
        )
        acknowledged_event = MagicMock(
            id=1,
            acknowledged=True,
            acknowledged_at=datetime.now(timezone.utc),
        )

        mock_alert_repo.get_event_by_id = AsyncMock(return_value=mock_event)
        mock_alert_repo.acknowledge_event = AsyncMock(return_value=acknowledged_event)

        result = await notification_service.acknowledge_notification(
            notification_id=1,
            user_id=10,
        )

        assert result["id"] == 1
        assert result["acknowledged"] is True
        assert result["acknowledged_at"] is not None
        mock_alert_repo.get_event_by_id.assert_called_once_with(1)
        mock_alert_repo.acknowledge_event.assert_called_once_with(mock_event, 10)

    async def test_acknowledge_notification_not_found(
        self,
        notification_service,
        mock_alert_repo,
    ):
        """Test acknowledge notification that doesn't exist."""
        notification_service.alert_repo = mock_alert_repo
        mock_alert_repo.get_event_by_id = AsyncMock(return_value=None)

        with pytest.raises(ValueError, match="Notification not found"):
            await notification_service.acknowledge_notification(
                notification_id=999,
                user_id=10,
            )

    async def test_acknowledge_all_notifications(
        self,
        notification_service,
        mock_alert_repo,
    ):
        """Test mark all notifications as read."""
        notification_service.alert_repo = mock_alert_repo
        mock_alert_repo.acknowledge_all_events = AsyncMock(return_value=3)

        count = await notification_service.acknowledge_all_notifications(
            workspace_id=1,
            user_id=10,
        )

        assert count == 3
        mock_alert_repo.acknowledge_all_events.assert_called_once_with(1, 10)
