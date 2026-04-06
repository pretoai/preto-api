"""Workspace model."""

from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import PlanTier
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.guardrail import GuardrailConfig
    from app.models.payment_event import PaymentEvent
    from app.models.pii_masking import DocumentType, PIIMaskingRule
    from app.models.routing import RoutingConfig
    from app.models.subscription import Subscription
    from app.models.workspace_member import WorkspaceMember


class Workspace(Base, TimestampMixin):
    """Workspace/Organization model."""

    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)

    # Billing
    plan: Mapped[str] = mapped_column(
        String(50),
        default=PlanTier.FREE.value,
        nullable=False,
    )
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    razorpay_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    plan_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Settings
    timezone: Mapped[str] = mapped_column(String(50), default="UTC", nullable=False)
    monthly_budget: Mapped[int | None] = mapped_column(Integer, nullable=True)  # in cents

    # Privacy Settings
    log_prompts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    log_completions: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Workspace Deletion (Gap #2)
    deletion_scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    deletion_requested_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deletion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Shareable Invite Link (Gap #9)
    invite_link_token: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    invite_link_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Budget Enforcement (Phase 1 - Fix #2)
    budget_enforcement_mode: Mapped[str] = mapped_column(
        String(20),
        default="none",
        nullable=False,
    )
    monthly_spend_cap: Mapped[float | None] = mapped_column(
        sa.Float,
        nullable=True,  # in USD
    )

    # Token-based rate limiting (WS12)
    tpm_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rpm_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # PII Masking (Phase 3.1)
    document_pii_masking_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default="false"
    )
    pii_masking_template: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Response Cache (Gap 3)
    cache_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default="false"
    )
    cache_ttl_seconds: Mapped[int] = mapped_column(
        Integer, default=3600, nullable=False, server_default="3600"
    )

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    members: Mapped[list["WorkspaceMember"]] = relationship(
        "WorkspaceMember",
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    routing_config: Mapped["RoutingConfig | None"] = relationship(
        "RoutingConfig", back_populates="workspace", uselist=False, cascade="all, delete-orphan"
    )
    guardrail_config: Mapped["GuardrailConfig | None"] = relationship(
        "GuardrailConfig", back_populates="workspace", uselist=False, cascade="all, delete-orphan"
    )
    subscriptions: Mapped[list["Subscription"]] = relationship(
        "Subscription", back_populates="workspace", cascade="all, delete-orphan"
    )
    payment_events: Mapped[list["PaymentEvent"]] = relationship(
        "PaymentEvent", back_populates="workspace", cascade="all, delete-orphan"
    )
    pii_masking_rules: Mapped[list["PIIMaskingRule"]] = relationship(
        "PIIMaskingRule", back_populates="workspace", cascade="all, delete-orphan"
    )
    document_types: Mapped[list["DocumentType"]] = relationship(
        "DocumentType", back_populates="workspace", cascade="all, delete-orphan"
    )

    @property
    def log_prompts_and_completions(self) -> bool:
        """Helper property for privacy enforcement (Gap #3).

        Returns True only if both log_prompts AND log_completions are enabled.
        """
        return self.log_prompts and self.log_completions

    def __repr__(self) -> str:
        """String representation."""
        return f"<Workspace(id={self.id}, name={self.name}, plan={self.plan})>"
