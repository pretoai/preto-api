"""Developer recommendation model — generated findings for individual developers."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class DevRecommendation(Base, TimestampMixin):
    """A generated developer recommendation, tied to a rule and a detection period.

    Partial unique index (uq_dev_rec_active) on (workspace_id, rule_id, tool_name)
    WHERE status IN ('active', 'snoozed') prevents duplicate active findings —
    the same pattern as the existing `recommendations` table.
    """

    __tablename__ = "dev_recommendations"
    __table_args__ = (
        # Prevent duplicate active/snoozed findings for the same rule+tool+workspace
        Index(
            "uq_dev_rec_active",
            "workspace_id",
            "rule_id",
            "tool_name",
            unique=True,
            postgresql_where=text("status IN ('active', 'snoozed')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Scope
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rule_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("dev_recommendation_rules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Which tool triggered this finding ('' = cross-tool)
    tool_name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="",
        server_default="''",
        index=True,
    )

    # Optional session link
    session_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Detection period
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Content (denormalised from the rule so it's immutable after creation)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="medium",
        server_default="'medium'",
    )  # high, medium, low

    # Savings estimate
    estimated_savings_cents_monthly: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    estimated_savings_label: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )  # Human-readable, e.g. "~30% of weekly credits"

    # Rule-specific evidence shown on the recommendation card
    evidence: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Status lifecycle: active → dismissed | snoozed | expired
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
        server_default="'active'",
        index=True,
    )

    # Dismissal
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dismissal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Snooze
    remind_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Expiry
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<DevRecommendation(id={self.id}, rule_id={self.rule_id}, "
            f"tool={self.tool_name}, status={self.status})>"
        )
