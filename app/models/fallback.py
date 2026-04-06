"""Fallback routing chain and target models."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    pass


class FallbackChain(Base, TimestampMixin):
    """One fallback chain per workspace — defines retry behaviour on provider errors."""

    __tablename__ = "fallback_chains"
    __table_args__ = (
        CheckConstraint("max_retries BETWEEN 1 AND 5", name="ck_fallback_chains_max_retries"),
        CheckConstraint("cooldown_ms BETWEEN 0 AND 5000", name="ck_fallback_chains_cooldown_ms"),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default="gen_random_uuid()",
    )
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        unique=True,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    cooldown_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=100)

    targets: Mapped[list[FallbackTarget]] = relationship(
        "FallbackTarget",
        back_populates="chain",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"<FallbackChain(workspace_id={self.workspace_id}, enabled={self.enabled})>"


class FallbackTarget(Base):
    """One entry in the fallback chain — a provider + model to try on failure."""

    __tablename__ = "fallback_targets"
    __table_args__ = ()

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        server_default="gen_random_uuid()",
    )
    fallback_chain_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("fallback_chains.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)

    chain: Mapped[FallbackChain] = relationship("FallbackChain", back_populates="targets")

    def __repr__(self) -> str:
        return f"<FallbackTarget(provider={self.provider}, model={self.model}, priority={self.priority})>"
