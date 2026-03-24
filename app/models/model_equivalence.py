"""Model equivalence mapping for cross-provider cost savings recommendations."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ModelEquivalence(Base):
    """Cross-provider model equivalence mapping.

    Maintained by Preto.ai (BR-NEW-32) — not user-customizable.
    Seeded via migration ws13001 and updated by Preto engineering as
    new model equivalences are benchmarked.
    """

    __tablename__ = "model_equivalences"
    __table_args__ = (
        UniqueConstraint(
            "from_model", "from_provider", "to_model", "to_provider",
            name="uq_model_equivalence",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_model: Mapped[str] = mapped_column(String(100), nullable=False)
    from_provider: Mapped[str] = mapped_column(String(50), nullable=False)
    to_model: Mapped[str] = mapped_column(String(100), nullable=False)
    to_provider: Mapped[str] = mapped_column(String(50), nullable=False)
    savings_pct: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return (
            f"<ModelEquivalence({self.from_provider}/{self.from_model} → "
            f"{self.to_provider}/{self.to_model}, -{self.savings_pct}%)>"
        )
