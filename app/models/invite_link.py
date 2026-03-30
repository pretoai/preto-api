"""Shareable invite link model (Gap #9)."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import WorkspaceRole
from app.models.base import Base, TimestampMixin


class InviteLink(Base, TimestampMixin):
    """Shareable invite link model (Gap #9).

    Unlike email-based invites, shareable links can be used by anyone who has the URL.
    Only one active link per workspace at a time.
    """

    __tablename__ = "invite_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Foreign Keys
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,  # Only one active link per workspace
        index=True,
    )
    created_by_user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Link Details
    token: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )  # Secure random token
    role: Mapped[str] = mapped_column(
        String(50),
        default=WorkspaceRole.MEMBER.value,
        nullable=False,
    )  # Role assigned to users who join via link

    # Status
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    # Timestamps
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )  # Optional expiration
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    revoked_by_user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Usage Tracking
    used_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )  # Number of times used
    max_uses: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )  # Optional usage limit

    def __repr__(self) -> str:
        """String representation."""
        return f"<InviteLink(id={self.id}, workspace_id={self.workspace_id}, used={self.used_count})>"

    @property
    def is_expired(self) -> bool:
        """Check if link is expired."""
        if not self.is_active or self.revoked_at:
            return True

        if self.expires_at and self.expires_at < datetime.now(timezone.utc):
            return True

        if self.max_uses and self.used_count >= self.max_uses:
            return True

        return False
