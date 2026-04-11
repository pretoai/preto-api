"""Developer profile model — per-user configuration for the preto daemon."""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class DeveloperProfile(Base, TimestampMixin):
    """Per-user, per-workspace configuration for the preto developer daemon.

    Tracks which AI coding tools are connected, each tool's subscription plan,
    privacy settings, digest preferences, and daemon heartbeat state.
    One row per (user_id, workspace_id) pair.
    """

    __tablename__ = "developer_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Owner
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Connected tools — list of enabled tool names
    # e.g. ["claude_code", "codex"]
    tools_enabled: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )

    # Plan types per tool — {"claude_code": "max5", "codex": "api"}
    plan_types: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Billing modes per tool — {"claude_code": "subscription"}
    billing_modes: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Privacy settings
    privacy_send_prompts: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    privacy_send_file_paths: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    privacy_send_commands: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Weekly digest
    digest_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    digest_day_of_week: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default="1",
    )  # 1 = Monday (ISO weekday)

    # Daemon heartbeat
    last_daemon_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    daemon_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    daemon_os: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Onboarding mode — controls which dashboard view is shown by default
    # 'developer' = dev credit intelligence view
    # 'app'       = existing proxy monitoring view (set for existing users)
    onboarding_mode: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="developer",
        server_default="'developer'",
    )
    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    def __repr__(self) -> str:
        return (
            f"<DeveloperProfile(id={self.id}, user_id={self.user_id}, "
            f"workspace_id={self.workspace_id}, tools={self.tools_enabled})>"
        )
