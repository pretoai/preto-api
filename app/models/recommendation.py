"""Recommendation model for cost optimization suggestions."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import RecommendationStatus
from app.models.base import Base, TimestampMixin


class Recommendation(Base, TimestampMixin):
    """Cost optimization recommendation model."""

    __tablename__ = "recommendations"
    __table_args__ = (
        # RC-01/RC-10: Prevent duplicate active/snoozed recommendations per workspace+type+title
        Index(
            "uq_recommendation_active",
            "workspace_id",
            "type",
            "title",
            unique=True,
            postgresql_where=text("status IN ('active', 'snoozed')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Foreign Keys
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Recommendation Details
    type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    # Savings Estimation
    estimated_savings_cents_monthly: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_savings_percentage: Mapped[float] = mapped_column(Integer, nullable=False)

    # Evidence (JSON object with specific metrics)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    # Implementation Guide
    implementation_guide: Mapped[str] = mapped_column(Text, nullable=False)
    implementation_difficulty: Mapped[str] = mapped_column(
        String(20),
        default="medium",
        nullable=False,
    )  # easy, medium, hard

    # Status Tracking
    status: Mapped[str] = mapped_column(
        String(50),
        default=RecommendationStatus.ACTIVE.value,
        nullable=False,
        index=True,
    )

    # Implementation Tracking
    implemented_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    implemented_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Savings Tracking (actual savings after implementation)
    actual_savings_cents_monthly: Mapped[int | None] = mapped_column(Integer, nullable=True)
    savings_calculated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Dismissal Tracking
    dismissed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    dismissed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dismissal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Snooze tracking
    remind_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Expiry (recommendations can expire if no longer relevant)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    def __repr__(self) -> str:
        """String representation."""
        return f"<Recommendation(id={self.id}, type={self.type}, status={self.status})>"
