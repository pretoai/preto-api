"""Recommendations API endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_user, get_current_workspace, get_db
from app.core.constants import RecommendationStatus
from app.core.permissions import require_permission
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.recommendations import (
    DismissRecommendationRequest,
    DismissRecommendationResponse,
    GenerateRecommendationsRequest,
    GenerateRecommendationsResponse,
    ImplementRecommendationResponse,
    RecommendationResponse,
    RecommendationSummary,
    SnoozeRecommendationRequest,
    SnoozeRecommendationResponse,
    UpdateSavingsRequest,
    UpdateSavingsResponse,
)
from app.services.recommendation_service import RecommendationService

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("", response_model=list[RecommendationResponse])
async def get_recommendations(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
    status: str | None = Query(None, description="Filter by status"),
) -> list[RecommendationResponse]:
    """
    Get all recommendations for workspace.

    Optionally filter by status: active, implemented, dismissed, expired.

    Returns recommendations sorted by estimated savings (highest first).
    """
    recommendation_service = RecommendationService(db)
    recommendations = await recommendation_service.get_recommendations(
        workspace.id,
        status,
    )

    return [RecommendationResponse(**rec) for rec in recommendations]


@router.get("/summary", response_model=RecommendationSummary)
async def get_recommendation_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RecommendationSummary:
    """
    Get summary of recommendations for workspace.

    Returns counts by status and total savings (estimated + actual).
    """
    recommendation_service = RecommendationService(db)

    # Get all recommendations
    all_recs = await recommendation_service.get_recommendations(workspace.id)

    # Calculate summary
    active = [r for r in all_recs if r["status"] == RecommendationStatus.ACTIVE.value]
    implemented = [r for r in all_recs if r["status"] == RecommendationStatus.IMPLEMENTED.value]
    dismissed = [r for r in all_recs if r["status"] == RecommendationStatus.DISMISSED.value]
    snoozed = [r for r in all_recs if r["status"] == RecommendationStatus.SNOOZED.value]

    total_estimated = sum(r["estimated_savings_cents_monthly"] for r in active)
    total_actual = sum(
        r["actual_savings_cents_monthly"] or 0
        for r in implemented
        if r["actual_savings_cents_monthly"]
    )

    return RecommendationSummary(
        total_recommendations=len(all_recs),
        active_recommendations=len(active),
        implemented_recommendations=len(implemented),
        dismissed_recommendations=len(dismissed),
        total_estimated_savings_cents_monthly=total_estimated,
        total_actual_savings_cents_monthly=total_actual,
    )


@router.get("/{recommendation_id}", response_model=RecommendationResponse)
async def get_recommendation(
    recommendation_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RecommendationResponse:
    """Get a single recommendation by ID."""
    recommendation_service = RecommendationService(db)
    recs = await recommendation_service.get_recommendations(workspace.id)
    rec = next((r for r in recs if r["id"] == recommendation_id), None)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found")
    return RecommendationResponse(**rec)


@router.post("/generate", response_model=GenerateRecommendationsResponse)
@require_permission("recommendation:update")
async def generate_recommendations(
    data: GenerateRecommendationsRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GenerateRecommendationsResponse:
    """
    Generate recommendations for workspace.

    Analyzes recent usage (7-90 days) and generates recommendations
    using 5 detection rules:
    1. Context window optimization
    2. Model downgrade opportunities
    3. Caching opportunities
    4. Prompt compression
    5. Batching opportunities

    Deletes existing active recommendations before generating new ones.

    Requires: recommendation:update permission (MEMBER role or higher)
    """
    recommendation_service = RecommendationService(db)

    # Generate recommendations
    recommendation_ids = await recommendation_service.generate_recommendations_for_workspace(
        workspace.id,
        data.lookback_days,
    )

    return GenerateRecommendationsResponse(
        recommendations_created=len(recommendation_ids),
        recommendation_ids=recommendation_ids,
    )


@router.post("/{recommendation_id}/implement", response_model=ImplementRecommendationResponse)
@require_permission("recommendation:update")
async def implement_recommendation(
    recommendation_id: int,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ImplementRecommendationResponse:
    """
    Mark recommendation as implemented.

    Changes status from 'active' to 'implemented' and records
    implementation timestamp and user.

    After implementing, you can update actual savings to track accuracy.

    Requires: recommendation:update permission (MEMBER role or higher)
    """
    recommendation_service = RecommendationService(db)

    try:
        result = await recommendation_service.implement_recommendation(
            recommendation_id,
            current_user.id,
        )
        return ImplementRecommendationResponse(**result)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/{recommendation_id}/dismiss", response_model=DismissRecommendationResponse)
@require_permission("recommendation:update")
async def dismiss_recommendation(
    recommendation_id: int,
    data: DismissRecommendationRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DismissRecommendationResponse:
    """
    Dismiss recommendation.

    Changes status from 'active' to 'dismissed' with optional reason.

    Use this when a recommendation is not applicable or won't be implemented.

    Requires: recommendation:update permission (MEMBER role or higher)
    """
    recommendation_service = RecommendationService(db)

    try:
        result = await recommendation_service.dismiss_recommendation(
            recommendation_id,
            current_user.id,
            data.reason,
        )
        return DismissRecommendationResponse(**result)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/{recommendation_id}/snooze", response_model=SnoozeRecommendationResponse)
@require_permission("recommendation:update")
async def snooze_recommendation(
    recommendation_id: int,
    data: SnoozeRecommendationRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SnoozeRecommendationResponse:
    """
    Snooze recommendation until a future date.

    Changes status from 'active' to 'snoozed' with a remind_at timestamp.
    The recommendation will resurface after the snooze period.

    Requires: recommendation:update permission (MEMBER role or higher)
    """
    recommendation_service = RecommendationService(db)

    try:
        result = await recommendation_service.snooze_recommendation(
            recommendation_id,
            current_user.id,
            data.remind_at,
        )
        return SnoozeRecommendationResponse(**result)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/{recommendation_id}/savings", response_model=UpdateSavingsResponse)
@require_permission("recommendation:update")
async def update_savings(
    recommendation_id: int,
    data: UpdateSavingsRequest,
    current_member: Annotated[WorkspaceMember, Depends(get_current_member)],
    current_user: Annotated[User, Depends(get_current_user)],
    workspace: Annotated[Workspace, Depends(get_current_workspace)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UpdateSavingsResponse:
    """
    Update actual savings for implemented recommendation.

    Use this to track the accuracy of savings estimates after implementation.

    Calculates savings_accuracy_percent automatically.

    Requires: recommendation:update permission (MEMBER role or higher)
    Can only update savings for implemented recommendations.
    """
    recommendation_service = RecommendationService(db)

    try:
        result = await recommendation_service.update_savings(
            recommendation_id,
            data.actual_savings_cents_monthly,
        )
        return UpdateSavingsResponse(**result)

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
