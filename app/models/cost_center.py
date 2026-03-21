"""Cost center models for cost allocation."""

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class CostCenter(Base, TimestampMixin):
    """Cost center for tracking and allocating LLM costs."""

    __tablename__ = "cost_centers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    mappings: Mapped[list["CostCenterMapping"]] = relationship(
        "CostCenterMapping",
        back_populates="cost_center",
        cascade="all, delete-orphan",
    )


class CostCenterMapping(Base):
    """Mapping rule for assigning requests to cost centers."""

    __tablename__ = "cost_center_mappings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cost_center_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("cost_centers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    match_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # feature, user, environment, model
    match_value: Mapped[str] = mapped_column(String(255), nullable=False)

    cost_center: Mapped["CostCenter"] = relationship(
        "CostCenter", back_populates="mappings"
    )
