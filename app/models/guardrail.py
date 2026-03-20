"""Guardrail configuration model."""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.workspace import Workspace


class GuardrailConfig(Base, TimestampMixin):
    """Per-workspace guardrail configuration (PII masking, content filtering)."""

    __tablename__ = "guardrail_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # PII masking toggle
    pii_masking_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # Blocked topics / keywords (stored as JSON array)
    blocked_topics: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # Custom rules (freeform JSON for future extensibility)
    custom_rules_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Relationship
    workspace: Mapped["Workspace"] = relationship(
        "Workspace", back_populates="guardrail_config"
    )

    def __repr__(self) -> str:
        return f"<GuardrailConfig(workspace_id={self.workspace_id}, pii_masking={self.pii_masking_enabled})>"
