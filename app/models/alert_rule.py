"""Alert rule model."""

from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import AlertChannel, AlertType
from app.models.base import Base, TimestampMixin


class AlertRule(Base, TimestampMixin):
    """Alert rule configuration model."""

    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Foreign Keys
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Rule Details
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Threshold Configuration (varies by type)
    threshold_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    # Notification Channels
    channels: Mapped[list[str]] = mapped_column(JSON, nullable=False)

    # Channel-specific Configuration
    email_recipients: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    slack_webhook_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    webhook_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Deduplication (to prevent alert spam)
    cooldown_minutes: Mapped[int] = mapped_column(
        Integer,
        default=60,
        nullable=False,
    )

    def __repr__(self) -> str:
        """String representation."""
        return f"<AlertRule(id={self.id}, name={self.name}, type={self.type})>"
