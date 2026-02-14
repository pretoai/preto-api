"""Alert endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.alerts import (
    AlertEventDetailResponse,
    AlertEventListResponse,
    AlertEventResponse,
    AlertRuleCreate,
    AlertRuleDetailResponse,
    AlertRuleResponse,
    AlertRuleUpdate,
)
from app.services.alert_service import AlertService

router = APIRouter(prefix="/alerts", tags=["alerts"])


# Alert Rules


@router.post(
    "/rules",
    response_model=AlertRuleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create alert rule with plan tier enforcement (Gap #15)",
    description="Create a new alert rule. Plan tier enforcement: Free=EMAIL only, Pro=EMAIL+SLACK, Business=ALL.",
)
@require_permission("alert:create")
async def create_alert_rule(
    request: AlertRuleCreate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AlertRuleResponse:
    """
    Create alert rule with plan tier enforcement (Gap #15).

    Plan Tier Enforcement:
    - Free: EMAIL only
    - Pro: EMAIL + SLACK
    - Business: EMAIL + SLACK + WEBHOOK

    Raises:
        PlanLimitExceededException: If channel not allowed for plan tier
    """
    service = AlertService(db)
    rule = await service.create_alert_rule(
        workspace=workspace,
        name=request.name,
        alert_type=request.type,
        threshold_config=request.threshold_config,
        channels=request.channels,
        created_by_user_id=current_user.id,
        description=request.description,
        email_recipients=request.email_recipients,
        slack_webhook_url=request.slack_webhook_url,
        webhook_url=request.webhook_url,
        is_active=request.is_active,
        cooldown_minutes=request.cooldown_minutes,
    )

    return AlertRuleResponse(**rule)


@router.get(
    "/rules",
    response_model=list[AlertRuleResponse],
    summary="Get all alert rules",
    description="Get all alert rules for workspace.",
)
@require_permission("alert:read")
async def get_alert_rules(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[AlertRuleResponse]:
    """Get all alert rules for workspace."""
    service = AlertService(db)
    rules = await service.get_alert_rules(workspace.id)

    return [AlertRuleResponse(**rule) for rule in rules]


@router.get(
    "/rules/{rule_id}",
    response_model=AlertRuleDetailResponse,
    summary="Get alert rule detail",
    description="Get detailed alert rule by ID.",
)
@require_permission("alert:read")
async def get_alert_rule(
    rule_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> AlertRuleDetailResponse:
    """Get detailed alert rule by ID."""
    service = AlertService(db)
    rule = await service.alert_repo.get_rule_by_id(rule_id)

    if not rule or rule.workspace_id != workspace.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert rule not found",
        )

    return AlertRuleDetailResponse(
        id=rule.id,
        name=rule.name,
        type=rule.type,
        description=rule.description,
        threshold_config=rule.threshold_config,
        channels=rule.channels,
        email_recipients=rule.email_recipients,
        slack_webhook_url=rule.slack_webhook_url,
        webhook_url=rule.webhook_url,
        is_active=rule.is_active,
        cooldown_minutes=rule.cooldown_minutes,
        created_at=rule.created_at.isoformat(),
    )


@router.patch(
    "/rules/{rule_id}",
    response_model=AlertRuleResponse,
    summary="Update alert rule with plan tier enforcement",
    description="Update an existing alert rule. Plan tier enforcement applies to channel changes.",
)
@require_permission("alert:create")
async def update_alert_rule(
    rule_id: int,
    request: AlertRuleUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> AlertRuleResponse:
    """
    Update alert rule with plan tier enforcement.

    Plan tier enforcement applies if channels are being updated.
    """
    service = AlertService(db)

    # Build update dict
    update_data = {}
    if request.name is not None:
        update_data["name"] = request.name
    if request.description is not None:
        update_data["description"] = request.description
    if request.threshold_config is not None:
        update_data["threshold_config"] = request.threshold_config
    if request.channels is not None:
        update_data["channels"] = request.channels
    if request.email_recipients is not None:
        update_data["email_recipients"] = request.email_recipients
    if request.slack_webhook_url is not None:
        update_data["slack_webhook_url"] = request.slack_webhook_url
    if request.webhook_url is not None:
        update_data["webhook_url"] = request.webhook_url
    if request.is_active is not None:
        update_data["is_active"] = request.is_active
    if request.cooldown_minutes is not None:
        update_data["cooldown_minutes"] = request.cooldown_minutes

    rule = await service.update_alert_rule(
        rule_id=rule_id,
        workspace=workspace,
        **update_data,
    )

    return AlertRuleResponse(**rule)


@router.delete(
    "/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete alert rule",
    description="Delete an alert rule.",
)
@require_permission("alert:create")
async def delete_alert_rule(
    rule_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete alert rule."""
    service = AlertService(db)
    await service.delete_alert_rule(rule_id)


# Alert Events


@router.get(
    "/events",
    response_model=AlertEventListResponse,
    summary="Get alert events",
    description="Get alert events for workspace with pagination.",
)
@require_permission("alert:read")
async def get_alert_events(
    limit: int = 100,
    offset: int = 0,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> AlertEventListResponse:
    """
    Get alert events for workspace with pagination.

    Args:
        limit: Max results (1-1000, default: 100)
        offset: Pagination offset (default: 0)
    """
    # Cap limit
    if limit > 1000:
        limit = 1000
    if limit < 1:
        limit = 1

    service = AlertService(db)
    events = await service.get_alert_events(workspace.id, limit)

    # Get total count
    total = await service.alert_repo.get_workspace_events(
        workspace.id,
        limit=100000,  # Large limit for count
    )

    return AlertEventListResponse(
        events=[AlertEventResponse(**event) for event in events],
        total=len(total),
        limit=limit,
        offset=offset,
    )


@router.get(
    "/events/{event_id}",
    response_model=AlertEventDetailResponse,
    summary="Get alert event detail",
    description="Get detailed alert event by ID.",
)
@require_permission("alert:read")
async def get_alert_event(
    event_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> AlertEventDetailResponse:
    """Get detailed alert event by ID."""
    service = AlertService(db)
    event = await service.alert_repo.get_event_by_id(event_id)

    if not event or event.workspace_id != workspace.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert event not found",
        )

    return AlertEventDetailResponse(
        id=event.id,
        type=event.type,
        severity=event.severity,
        title=event.title,
        message=event.message,
        event_data=event.event_data,
        channels_notified=event.channels_notified,
        acknowledged=event.acknowledged,
        acknowledged_at=event.acknowledged_at.isoformat()
        if event.acknowledged_at
        else None,
        acknowledged_by_user_id=event.acknowledged_by_user_id,
        alert_rule_id=event.alert_rule_id,
        created_at=event.created_at.isoformat(),
    )
