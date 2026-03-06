"""Alert event model."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import AlertSeverity
from app.models.base import Base, TimestampMixin


class AlertEvent(Base, TimestampMixin):
    """Alert event/notification model (Gap #4 - includes acknowledged field)."""

    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Foreign Keys
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    alert_rule_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("alert_rules.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Event Details
    type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(
        String(20),
        default=AlertSeverity.INFO.value,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    # Event Data (JSON with specific metrics)
    event_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    # Notification Status
    channels_notified: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    # Acknowledgement (Gap #4 - for notification bell)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    acknowledged_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    def __repr__(self) -> str:
        """String representation."""
        return f"<AlertEvent(id={self.id}, type={self.type}, severity={self.severity})>"
