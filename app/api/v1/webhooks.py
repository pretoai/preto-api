"""Webhook endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.clickhouse import get_clickhouse_client
from app.core.permissions import require_permission
from app.models.webhook import WebhookConfig
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.webhooks import (
    WebhookCreate,
    WebhookDetailResponse,
    WebhookResponse,
    WebhookTestResponse,
    WebhookUpdate,
)
from app.services.webhook_delivery_service import WebhookDeliveryService

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.get(
    "",
    response_model=list[WebhookResponse],
    summary="List workspace webhooks",
)
@require_permission("alert:read")
async def list_webhooks(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[WebhookResponse]:
    """List all webhooks for the current workspace."""
    result = await db.execute(
        select(WebhookConfig)
        .where(WebhookConfig.workspace_id == workspace.id)
        .order_by(WebhookConfig.created_at.desc())
    )
    webhooks = result.scalars().all()

    return [
        WebhookResponse(
            id=w.id,
            name=w.name,
            url=w.url,
            events=w.events,
            is_active=w.is_active,
            created_at=w.created_at.isoformat(),
        )
        for w in webhooks
    ]


@router.post(
    "",
    response_model=WebhookDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create webhook",
)
@require_permission("alert:create")
async def create_webhook(
    request: WebhookCreate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> WebhookDetailResponse:
    """Create a new webhook for the current workspace."""
    webhook = WebhookConfig(
        workspace_id=workspace.id,
        name=request.name,
        url=request.url,
        secret=request.secret,
        events=request.events,
        is_active=request.is_active,
    )
    db.add(webhook)
    await db.commit()
    await db.refresh(webhook)

    return WebhookDetailResponse(
        id=webhook.id,
        name=webhook.name,
        url=webhook.url,
        events=webhook.events,
        is_active=webhook.is_active,
        secret_hint=webhook.secret[:4] + "****",
        created_at=webhook.created_at.isoformat(),
        updated_at=webhook.updated_at.isoformat(),
    )


@router.put(
    "/{webhook_id}",
    response_model=WebhookDetailResponse,
    summary="Update webhook",
)
@require_permission("alert:create")
async def update_webhook(
    webhook_id: int,
    request: WebhookUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> WebhookDetailResponse:
    """Update an existing webhook."""
    result = await db.execute(
        select(WebhookConfig).where(
            WebhookConfig.id == webhook_id,
            WebhookConfig.workspace_id == workspace.id,
        )
    )
    webhook = result.scalar_one_or_none()

    if not webhook:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Webhook not found",
        )

    if request.name is not None:
        webhook.name = request.name
    if request.url is not None:
        webhook.url = request.url
    if request.secret is not None:
        webhook.secret = request.secret
    if request.events is not None:
        webhook.events = request.events
    if request.is_active is not None:
        webhook.is_active = request.is_active

    await db.commit()
    await db.refresh(webhook)

    return WebhookDetailResponse(
        id=webhook.id,
        name=webhook.name,
        url=webhook.url,
        events=webhook.events,
        is_active=webhook.is_active,
        secret_hint=webhook.secret[:4] + "****",
        created_at=webhook.created_at.isoformat(),
        updated_at=webhook.updated_at.isoformat(),
    )


@router.delete(
    "/{webhook_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete webhook",
)
@require_permission("alert:create")
async def delete_webhook(
    webhook_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a webhook."""
    result = await db.execute(
        select(WebhookConfig).where(
            WebhookConfig.id == webhook_id,
            WebhookConfig.workspace_id == workspace.id,
        )
    )
    webhook = result.scalar_one_or_none()

    if not webhook:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Webhook not found",
        )

    await db.delete(webhook)
    await db.commit()


@router.post(
    "/{webhook_id}/test",
    response_model=WebhookTestResponse,
    summary="Send test ping to webhook",
)
@require_permission("alert:create")
async def test_webhook(
    webhook_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> WebhookTestResponse:
    """Send a test ping event to the webhook URL."""
    result = await db.execute(
        select(WebhookConfig).where(
            WebhookConfig.id == webhook_id,
            WebhookConfig.workspace_id == workspace.id,
        )
    )
    webhook = result.scalar_one_or_none()

    if not webhook:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Webhook not found",
        )

    delivery_service = WebhookDeliveryService()
    result_data = await delivery_service.deliver(
        url=webhook.url,
        secret=webhook.secret,
        event_type="test.ping",
        payload={
            "type": "test.ping",
            "workspace_id": workspace.id,
            "message": "This is a test webhook delivery from Preto.ai",
        },
    )

    return WebhookTestResponse(
        success=result_data["success"],
        status_code=result_data.get("status_code"),
        error=result_data.get("error"),
        attempts=result_data["attempts"],
    )


@router.get(
    "/{webhook_id}/deliveries",
    summary="Get recent delivery log for a webhook",
)
@require_permission("alert:read")
async def get_webhook_deliveries(
    webhook_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return recent delivery attempts for a webhook from the ClickHouse delivery log."""
    result = await db.execute(
        select(WebhookConfig).where(
            WebhookConfig.id == webhook_id,
            WebhookConfig.workspace_id == workspace.id,
        )
    )
    webhook = result.scalar_one_or_none()
    if not webhook:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook not found")

    try:
        ch = get_clickhouse_client()
        rows = ch.query(
            """
            SELECT event_type, status_code, attempts, success, error, timestamp
            FROM webhook_delivery_log
            WHERE url = {url:String}
            ORDER BY timestamp DESC
            LIMIT {limit:Int32}
            """,
            parameters={"url": webhook.url, "limit": limit},
        ).result_rows
        deliveries = [
            {
                "event_type": r[0],
                "status_code": r[1],
                "attempts": r[2],
                "success": bool(r[3]),
                "error": r[4] or None,
                "delivered_at": r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5]),
            }
            for r in rows
        ]
    except Exception:
        deliveries = []

    return {"webhook_id": webhook_id, "deliveries": deliveries}
