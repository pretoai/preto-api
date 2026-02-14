"""Settings endpoints with data export and privacy (Gaps #3, #5)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.settings import (
    DataExportRequest,
    DataExportResponse,
    GeneralSettingsResponse,
    GeneralSettingsUpdate,
    PrivacySettingsResponse,
    PrivacySettingsUpdate,
)
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/settings", tags=["settings"])


# Privacy Settings (Gap #3)


@router.get(
    "/privacy",
    response_model=PrivacySettingsResponse,
    summary="Get privacy settings (Gap #3)",
    description="Get current privacy settings for request logging.",
)
@require_permission("settings:read")
async def get_privacy_settings(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> PrivacySettingsResponse:
    """Get privacy settings (Gap #3)."""
    return PrivacySettingsResponse(
        log_prompts=workspace.log_prompts,
        log_completions=workspace.log_completions,
    )


@router.patch(
    "/privacy",
    response_model=PrivacySettingsResponse,
    summary="Update privacy settings (Gap #3)",
    description="Update privacy settings. Disabling logging queues retroactive deletion of existing data within 24h.",
)
@require_permission("settings:write")
async def update_privacy_settings(
    request: PrivacySettingsUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> PrivacySettingsResponse:
    """
    Update privacy settings with prompt deletion queuing (Gap #3).

    When logging is disabled, existing prompts/completions are queued for
    deletion and will be removed within 24 hours by background job.
    """
    service = SettingsService(db)

    try:
        result = await service.update_privacy_settings(
            workspace_id=workspace.id,
            log_prompts=request.log_prompts,
            log_completions=request.log_completions,
        )
        await db.commit()
        return PrivacySettingsResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# General Settings


@router.get(
    "/general",
    response_model=GeneralSettingsResponse,
    summary="Get general settings",
    description="Get general workspace settings (timezone, budget).",
)
@require_permission("settings:read")
async def get_general_settings(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
) -> GeneralSettingsResponse:
    """Get general settings."""
    return GeneralSettingsResponse(
        timezone=workspace.timezone,
        monthly_budget=workspace.monthly_budget,
    )


@router.patch(
    "/general",
    response_model=GeneralSettingsResponse,
    summary="Update general settings",
    description="Update general workspace settings.",
)
@require_permission("settings:write")
async def update_general_settings(
    request: GeneralSettingsUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> GeneralSettingsResponse:
    """Update general settings."""
    service = SettingsService(db)

    try:
        result = await service.update_general_settings(
            workspace_id=workspace.id,
            timezone=request.timezone,
            monthly_budget=request.monthly_budget,
        )
        await db.commit()
        return GeneralSettingsResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


# Data Export (Gap #5 - GDPR Compliance)


@router.post(
    "/privacy/export-all",
    response_model=DataExportResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Export all data (Gap #5 - GDPR)",
    description="Queue data export for GDPR compliance. Export sent via email within 1 hour.",
)
@require_permission("settings:write")
async def export_all_data(
    request: DataExportRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DataExportResponse:
    """
    Export all workspace data (Gap #5 - GDPR compliance).

    Queues background job to export:
    - Workspace metadata
    - Team members
    - API keys (encrypted)
    - Alert rules and events
    - Recommendations
    - Request logs (if privacy allows)
    - Usage data

    Export link sent via email when ready (typically within 1 hour).
    """
    service = SettingsService(db)

    try:
        result = await service.export_all_data(
            workspace_id=workspace.id,
            requested_by_user_id=current_user.id,
        )
        await db.commit()
        return DataExportResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
