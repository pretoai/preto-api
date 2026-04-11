"""Weekly digest model — stored weekly summary for developer users."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class WeeklyDigest(Base, TimestampMixin):
    """Stored weekly digest data for a developer user.

    One row per (workspace_id, user_id, week_start). Unique constraint prevents
    duplicate digests. The `digest_data` column holds the full serialised payload
    so historical digests can be rendered without re-querying ClickHouse.
    """

    __tablename__ = "weekly_digests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Scope
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Week boundaries (ISO week, inclusive)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    week_end: Mapped[date] = mapped_column(Date, nullable=False)

    # Summary metrics (denormalised for fast dashboard rendering)
    total_sessions: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_turns: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    total_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4),
        nullable=False,
        server_default="0",
    )

    # Per-tool breakdown — {"claude_code": {"sessions": 12, "tokens": 340000, "cost_usd": 8.40}}
    tool_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Per-model breakdown — {"claude-sonnet-4-6": {"tokens": 200000, "cost_usd": 5.00}}
    model_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Top recommendations active during this week (list of summary dicts)
    top_recommendations: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )

    # Quota/plan status snapshot at digest generation time
    quota_status: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Week-over-week spend change percentage (null for first digest)
    wow_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)

    # Full serialised payload for rendering historical digests
    digest_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Email delivery tracking
    email_sent: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<WeeklyDigest(id={self.id}, user_id={self.user_id}, "
            f"week={self.week_start}, cost_usd={self.total_cost_usd})>"
        )
