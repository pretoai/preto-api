"""Notification schemas for bell & badges (Gap #4 CRITICAL)."""

from pydantic import BaseModel


class NotificationBadgeResponse(BaseModel):
    """Notification badge count response (Gap #4)."""

    unread_count: int


class NotificationItemResponse(BaseModel):
    """Notification item for bell dropdown (Gap #4)."""

    id: int
    type: str
    severity: str
    title: str
    message: str
    acknowledged: bool
    created_at: str


class NotificationListResponse(BaseModel):
    """List of recent notifications for bell dropdown (Gap #4)."""

    notifications: list[NotificationItemResponse]
    unread_count: int


class NotificationAcknowledgeResponse(BaseModel):
    """Notification acknowledge response (Gap #4)."""

    id: int
    acknowledged: bool
    acknowledged_at: str | None


class NotificationAcknowledgeAllResponse(BaseModel):
    """Acknowledge all notifications response (Gap #4)."""

    count: int
