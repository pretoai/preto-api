"""Recommendation repository for data access."""

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import RecommendationStatus
from app.models.recommendation import Recommendation

logger = logging.getLogger(__name__)


class RecommendationRepository:
    """Repository for Recommendation model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    async def get_by_id(self, recommendation_id: int) -> Recommendation | None:
        """Get recommendation by ID."""
        result = await self.db.execute(
            select(Recommendation).where(Recommendation.id == recommendation_id)
        )
        return result.scalar_one_or_none()

    async def get_by_id_for_update(self, recommendation_id: int) -> Recommendation | None:
        """Get recommendation by ID with row-level lock (RC-03, RC-04, RC-09)."""
        result = await self.db.execute(
            select(Recommendation)
            .where(Recommendation.id == recommendation_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def get_workspace_recommendations(
        self,
        workspace_id: int,
        status: str | None = None,
    ) -> list[Recommendation]:
        """Get all recommendations for workspace, optionally filtered by status."""
        query = select(Recommendation).where(Recommendation.workspace_id == workspace_id)

        if status:
            query = query.where(Recommendation.status == status)

        query = query.order_by(
            Recommendation.estimated_savings_cents_monthly.desc(),
            Recommendation.created_at.desc(),
        )

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_workspace_recommendations_for_update(
        self,
        workspace_id: int,
        status: str | None = None,
    ) -> list[Recommendation]:
        """Get workspace recommendations with row-level locks (RC-03).

        Locks the selected rows for the duration of the transaction,
        preventing concurrent mutations from the nightly task or user actions.
        """
        query = (
            select(Recommendation)
            .where(Recommendation.workspace_id == workspace_id)
            .with_for_update()
        )

        if status:
            query = query.where(Recommendation.status == status)

        query = query.order_by(
            Recommendation.estimated_savings_cents_monthly.desc(),
            Recommendation.created_at.desc(),
        )

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_active_recommendations(
        self,
        workspace_id: int,
    ) -> list[Recommendation]:
        """Get all active recommendations for workspace."""
        return await self.get_workspace_recommendations(
            workspace_id,
            status=RecommendationStatus.ACTIVE.value,
        )

    async def create(self, **kwargs) -> Recommendation | None:
        """Create new recommendation.

        Returns None if a duplicate active/snoozed recommendation already exists
        (caught by the partial unique index uq_recommendation_active).
        """
        recommendation = Recommendation(**kwargs)
        self.db.add(recommendation)
        try:
            await self.db.flush()
            await self.db.refresh(recommendation)
            return recommendation
        except IntegrityError:
            # RC-01/RC-10: Partial unique index prevents duplicates
            await self.db.rollback()
            logger.info(
                "Skipped duplicate recommendation: workspace=%s type=%s title=%s",
                kwargs.get("workspace_id"),
                kwargs.get("type"),
                kwargs.get("title"),
            )
            return None

    async def update(
        self,
        recommendation: Recommendation,
        **kwargs,
    ) -> Recommendation:
        """Update recommendation."""
        for key, value in kwargs.items():
            setattr(recommendation, key, value)

        await self.db.flush()
        await self.db.refresh(recommendation)
        return recommendation

    async def mark_as_implemented(
        self,
        recommendation: Recommendation,
        user_id: int,
    ) -> Recommendation:
        """Mark recommendation as implemented."""
        recommendation.status = RecommendationStatus.IMPLEMENTED.value
        recommendation.implemented_at = datetime.now(UTC)
        recommendation.implemented_by_user_id = user_id

        await self.db.flush()
        await self.db.refresh(recommendation)
        return recommendation

    async def mark_as_dismissed(
        self,
        recommendation: Recommendation,
        user_id: int,
        reason: str | None = None,
    ) -> Recommendation:
        """Mark recommendation as dismissed."""
        recommendation.status = RecommendationStatus.DISMISSED.value
        recommendation.dismissed_at = datetime.now(UTC)
        recommendation.dismissed_by_user_id = user_id
        recommendation.dismissal_reason = reason

        await self.db.flush()
        await self.db.refresh(recommendation)
        return recommendation

    async def update_savings(
        self,
        recommendation: Recommendation,
        actual_savings_cents_monthly: int,
    ) -> Recommendation:
        """Update actual savings for implemented recommendation."""
        recommendation.actual_savings_cents_monthly = actual_savings_cents_monthly
        recommendation.savings_calculated_at = datetime.now(UTC)

        await self.db.flush()
        await self.db.refresh(recommendation)
        return recommendation

    async def delete(self, recommendation: Recommendation) -> None:
        """Delete recommendation."""
        await self.db.delete(recommendation)
        await self.db.flush()

    async def delete_workspace_recommendations(
        self,
        workspace_id: int,
        status: str | None = None,
    ) -> int:
        """Delete all recommendations for workspace (optionally filtered by status)."""
        recommendations = await self.get_workspace_recommendations(workspace_id, status)

        for rec in recommendations:
            await self.db.delete(rec)

        await self.db.flush()
        return len(recommendations)
