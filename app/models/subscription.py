"""Subscription model for payment provider subscriptions."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.payment_event import PaymentEvent
    from app.models.workspace import Workspace


class Subscription(Base, TimestampMixin):
    """Tracks the active payment-provider subscription for a workspace."""

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Payment provider details
    provider: Mapped[str] = mapped_column(String(50), nullable=False)  # "razorpay" | "stripe"
    provider_subscription_id: Mapped[str] = mapped_column(
        String(255), nullable=False, index=True, unique=True
    )
    provider_customer_id: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_plan_id: Mapped[str] = mapped_column(String(255), nullable=False)

    # Mapped plan tier (e.g. "pro", "business", "scale")
    plan: Mapped[str] = mapped_column(String(50), nullable=False)

    # Subscription lifecycle
    status: Mapped[str] = mapped_column(String(50), nullable=False)  # created/active/halted/cancelled
    current_period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="subscriptions")
    payment_events: Mapped[list["PaymentEvent"]] = relationship(
        "PaymentEvent",
        back_populates="subscription",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"<Subscription(id={self.id}, workspace_id={self.workspace_id}, "
            f"provider={self.provider}, status={self.status})>"
        )
