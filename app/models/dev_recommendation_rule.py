"""Developer recommendation rule model — static catalog of 111 detection rules."""

from typing import Any

from sqlalchemy import Boolean, Integer, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class DevRecommendationRule(Base, TimestampMixin):
    """Static catalog of developer AI credit intelligence recommendation rules.

    P0 rules (priority=0) are seeded active and run every 6 hours.
    P1–P3 rules are seeded inactive (is_active=False) and activated as they
    are fully implemented.
    """

    __tablename__ = "dev_recommendation_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Unique human-readable rule identifier, e.g. "DR-P0-C01"
    rule_code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)

    # Priority tier: 0=P0 (run every 6h), 1=P1 (daily), 2=P2 (weekly), 3=P3 (weekly+30d)
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, index=True)

    # Rule category for UI grouping
    category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )  # cost, quota, session, cache

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    # Configurable detection thresholds (e.g. {"spike_multiplier": 3.0})
    threshold_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Toggle: inactive rules are skipped by the detection engine
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
        index=True,
    )

    # Tier gate: 'free' or 'paid' (prompt-powered rules require paid tier)
    tier_required: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="free",
        server_default="'free'",
    )

    def __repr__(self) -> str:
        return (
            f"<DevRecommendationRule(id={self.id}, code={self.rule_code}, "
            f"priority=P{self.priority}, active={self.is_active})>"
        )
