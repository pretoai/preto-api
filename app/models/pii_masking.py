"""PII masking models — rule hierarchy and document type registry."""

from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.workspace import Workspace


class PIIMaskingRule(Base):
    """Per-workspace PII masking rules with three-level hierarchy.

    rule_level is one of: "workspace" | "document_type" | "feature_tag".
    scope_value is NULL for workspace-level rules, the document type key or
    feature tag string for the other two levels.

    entity_rules JSON shape:
        {
          "ENTITY_TYPE": {
            "action": "redact" | "hash" | "partial_mask" | "detect_only" | "ignore",
            "strategy": "redact" | "hash" | "partial_mask",
            "confidence_threshold": 0.0-1.0
          },
          ...
        }
    """

    __tablename__ = "pii_masking_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rule_level: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entity_rules: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=sa.text("now()"),
        onupdate=sa.text("now()"),
        nullable=False,
    )

    workspace: Mapped["Workspace"] = relationship(
        "Workspace", back_populates="pii_masking_rules"
    )

    def __repr__(self) -> str:
        return (
            f"<PIIMaskingRule(workspace_id={self.workspace_id}, "
            f"level={self.rule_level}, scope={self.scope_value})>"
        )


class DocumentType(Base):
    """Document type registry per workspace.

    Predefined types (is_predefined=True) are seeded globally and shared across
    all workspaces. Custom types are workspace-specific.
    """

    __tablename__ = "document_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    type_key: Mapped[str] = mapped_column(String(50), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_predefined: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )

    workspace: Mapped["Workspace"] = relationship(
        "Workspace", back_populates="document_types"
    )

    def __repr__(self) -> str:
        return (
            f"<DocumentType(workspace_id={self.workspace_id}, "
            f"key={self.type_key}, predefined={self.is_predefined})>"
        )
