"""Notification service for bell & badges (Gap #4 - CRITICAL)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.alert_repo import AlertRepository


class NotificationService:
    """Service for notification bell and badges (Gap #4)."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.alert_repo = AlertRepository(db)

    async def get_unread_count(self, workspace_id: int) -> int:
        """
        Get count of unacknowledged notifications (for badge - Gap #4).

        Returns:
            Count of unacknowledged alert events
        """
        return await self.alert_repo.get_unacknowledged_count(workspace_id)

    async def get_recent_notifications(
        self,
        workspace_id: int,
        limit: int = 5,
    ) -> list[dict]:
        """
        Get recent notifications for dropdown (Gap #4).

        Returns last N alert events (acknowledged + unacknowledged) for notification bell dropdown.

        Args:
            workspace_id: Workspace ID
            limit: Number of notifications to return (default: 5)

        Returns:
            List of recent notifications
        """
        events = await self.alert_repo.get_recent_events(workspace_id, limit)

        return [
            {
                "id": event.id,
                "type": event.type,
                "severity": event.severity,
                "title": event.title,
                "message": event.message,
                "acknowledged": event.acknowledged,
                "created_at": event.created_at.isoformat(),
            }
            for event in events
        ]

    async def acknowledge_notification(
        self,
        notification_id: int,
        user_id: int,
    ) -> dict:
        """
        Mark notification as read (Gap #4).

        Args:
            notification_id: Alert event ID
            user_id: User marking as read

        Returns:
            Updated notification

        Raises:
            ValueError: If notification not found
        """
        event = await self.alert_repo.get_event_by_id(notification_id)

        if not event:
            raise ValueError("Notification not found")

        event = await self.alert_repo.acknowledge_event(event, user_id)
        await self.db.commit()

        return {
            "id": event.id,
            "acknowledged": event.acknowledged,
            "acknowledged_at": event.acknowledged_at.isoformat()
            if event.acknowledged_at
            else None,
        }

    async def acknowledge_all_notifications(
        self,
        workspace_id: int,
        user_id: int,
    ) -> int:
        """
        Mark all notifications as read (Gap #4).

        Args:
            workspace_id: Workspace ID
            user_id: User marking all as read

        Returns:
            Count of acknowledged notifications
        """
        count = await self.alert_repo.acknowledge_all_events(workspace_id, user_id)
        await self.db.commit()

        return count
