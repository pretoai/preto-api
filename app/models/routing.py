"""Routing configuration and rules models."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.workspace import Workspace


class RoutingConfig(Base, TimestampMixin):
    """Per-workspace auto-routing configuration."""

    __tablename__ = "routing_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True, unique=True
    )

    # State
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Dry-run safety
    dry_run: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    dry_run_override: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Quality circuit breaker
    paused_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Confidence threshold (skip routing below this)
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.6, nullable=False)

    # Routing mode
    mode: Mapped[str] = mapped_column(String(50), default="rule_based", nullable=False)

    # Relationships
    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="routing_config")
    rules: Mapped[list["RoutingRule"]] = relationship(
        "RoutingRule", back_populates="routing_config", cascade="all, delete-orphan", order_by="RoutingRule.priority"
    )

    def __repr__(self) -> str:
        return f"<RoutingConfig(workspace_id={self.workspace_id}, enabled={self.enabled})>"


class RoutingRule(Base, TimestampMixin):
    """Individual routing rule for auto-routing."""

    __tablename__ = "routing_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    routing_config_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("routing_configs.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Rule identity
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)

    # Conditions (token-based)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Action
    target_model: Mapped[str] = mapped_column(String(255), nullable=False)
    target_provider: Mapped[str] = mapped_column(String(50), nullable=False)

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Optional description
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationship
    routing_config: Mapped["RoutingConfig"] = relationship("RoutingConfig", back_populates="rules")

    def __repr__(self) -> str:
        return f"<RoutingRule(id={self.id}, name={self.name}, target={self.target_model})>"
