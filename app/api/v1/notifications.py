"""Notification endpoints for bell & badges (Gap #4 CRITICAL)."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.notifications import (
    NotificationAcknowledgeAllResponse,
    NotificationAcknowledgeResponse,
    NotificationBadgeResponse,
    NotificationListResponse,
)
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "/unread-count",
    response_model=NotificationBadgeResponse,
    summary="Get unread notification count (Gap #4 - badge)",
    description="Get count of unacknowledged notifications for sidebar badge.",
)
@require_permission("notifications:read")
async def get_unread_count(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> NotificationBadgeResponse:
    """
    Get unread notification count (Gap #4 CRITICAL).

    Returns count of unacknowledged alert events for notification badge.
    """
    service = NotificationService(db)
    count = await service.get_unread_count(workspace.id)

    return NotificationBadgeResponse(unread_count=count)


@router.get(
    "/recent",
    response_model=NotificationListResponse,
    summary="Get recent notifications (Gap #4 - bell dropdown)",
    description="Get recent notifications for bell dropdown (last 5 by default).",
)
@require_permission("notifications:read")
async def get_recent_notifications(
    limit: int = 5,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> NotificationListResponse:
    """
    Get recent notifications (Gap #4 CRITICAL).

    Returns last N alert events (acknowledged + unacknowledged) for
    notification bell dropdown.

    Args:
        limit: Number of notifications to return (default: 5, max: 20)
    """
    # Limit cap
    if limit > 20:
        limit = 20

    service = NotificationService(db)
    notifications = await service.get_recent_notifications(workspace.id, limit)
    unread_count = await service.get_unread_count(workspace.id)

    return NotificationListResponse(
        notifications=notifications,
        unread_count=unread_count,
    )


@router.post(
    "/{notification_id}/acknowledge",
    response_model=NotificationAcknowledgeResponse,
    summary="Mark notification as read (Gap #4)",
    description="Mark a notification as acknowledged/read.",
)
@require_permission("notifications:write")
async def acknowledge_notification(
    notification_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> NotificationAcknowledgeResponse:
    """
    Mark notification as read (Gap #4 CRITICAL).

    Marks an alert event as acknowledged, which updates the badge count
    and marks it as read in the notification bell dropdown.

    Args:
        notification_id: Alert event ID
    """
    service = NotificationService(db)
    result = await service.acknowledge_notification(notification_id, current_user.id)

    return NotificationAcknowledgeResponse(**result)


@router.post(
    "/acknowledge-all",
    response_model=NotificationAcknowledgeAllResponse,
    summary="Mark all notifications as read (Gap #4)",
    description="Mark all notifications as acknowledged/read.",
)
@require_permission("notifications:write")
async def acknowledge_all_notifications(
    current_member: WorkspaceMember = Depends(get_current_member),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> NotificationAcknowledgeAllResponse:
    """
    Mark all notifications as read (Gap #4 CRITICAL).

    Marks all unacknowledged alert events as acknowledged, which clears
    the badge count and marks all as read in the notification bell dropdown.
    """
    service = NotificationService(db)
    count = await service.acknowledge_all_notifications(workspace.id, current_user.id)

    return NotificationAcknowledgeAllResponse(count=count)
