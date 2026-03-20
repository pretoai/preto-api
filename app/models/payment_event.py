"""PaymentEvent model for recording billing webhook events."""

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.subscription import Subscription
    from app.models.workspace import Workspace


class PaymentEvent(Base, TimestampMixin):
    """Immutable log of every billing event received from a payment provider."""

    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subscription_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("subscriptions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Provider event details
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)

    # Outcome
    status: Mapped[str] = mapped_column(String(50), nullable=False)  # processed / skipped / error
    action: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Raw payload (for debugging/auditing)
    raw_payload: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="payment_events")
    subscription: Mapped["Subscription | None"] = relationship(
        "Subscription", back_populates="payment_events"
    )

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"<PaymentEvent(id={self.id}, provider={self.provider}, "
            f"event_type={self.event_type}, status={self.status})>"
        )
