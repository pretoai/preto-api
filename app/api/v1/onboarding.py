"""Onboarding endpoints with first request polling (Gap #11)."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.onboarding import (
    FirstRequestResponse,
    OnboardingStatusResponse,
    QuickStartGuideResponse,
)
from app.services.onboarding_service import OnboardingService

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


@router.get(
    "/status",
    response_model=OnboardingStatusResponse,
    summary="Get onboarding status (returns auto-generated API key - Gap #11)",
    description="Get onboarding completion status with auto-generated API key hint.",
)
@require_permission("workspace:read")
async def get_onboarding_status(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> OnboardingStatusResponse:
    """
    Get onboarding status with auto-generated API key (Gap #11).

    Returns completion percentage and step details including the
    auto-generated API key hint from signup.
    """
    service = OnboardingService(db)
    result = await service.get_onboarding_status(workspace.id)
    return OnboardingStatusResponse(**result)


@router.get(
    "/check-first-request",
    response_model=FirstRequestResponse,
    summary="Poll for first request",
    description="Poll for first LLM request (called every 5 seconds by frontend).",
)
@require_permission("workspace:read")
async def check_first_request(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> FirstRequestResponse:
    """
    Poll for first request (frontend calls every 5 seconds).

    Uses Redis cache to minimize ClickHouse load.
    """
    service = OnboardingService(db)
    result = await service.check_first_request(workspace.id)
    return FirstRequestResponse(**result)


@router.get(
    "/quick-start",
    response_model=QuickStartGuideResponse,
    summary="Get quick start guide",
    description="Get code examples for popular languages.",
)
@require_permission("workspace:read")
async def get_quick_start_guide(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> QuickStartGuideResponse:
    """Get quick start guide with code examples."""
    service = OnboardingService(db)
    result = await service.get_quick_start_guide(workspace.id)
    return QuickStartGuideResponse(**result)
