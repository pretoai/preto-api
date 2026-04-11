"""Shared helper methods for DevRecommendationEngine."""
from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from app.models.dev_recommendation_rule import DevRecommendationRule


class _HelpersMixin:
    """Shared helpers mixed into DevRecommendationEngine."""

    _active_session_ids: list[str]  # set by engine __init__

    def _session_id_filter(self) -> str:
        """Return a ClickHouse AND clause filtering to active session IDs, or ''."""
        if not self._active_session_ids:
            return ""
        escaped = [sid.replace("'", "\\'") for sid in self._active_session_ids]
        ids_str = ", ".join(f"'{s}'" for s in escaped)
        return f"AND session_id IN ({ids_str})"

    def _make_rec(
        self,
        rule: DevRecommendationRule,
        *,
        start_date: date,
        end_date: date,
        tool_name: str = "",
        session_id: str | None = None,
        description: str,
        severity: str = "medium",
        savings_cents: int = 0,
        savings_label: str = "",
        evidence: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build a recommendation dict with all required keys."""
        return {
            "rule_id": rule.id,
            "tool_name": tool_name,
            "session_id": session_id,
            "title": rule.title,
            "description": description,
            "severity": severity,
            "estimated_savings_cents_monthly": savings_cents,
            "estimated_savings_label": savings_label,
            "evidence": evidence or {},
            "period_start": datetime.combine(start_date, datetime.min.time()).replace(tzinfo=UTC),
            "period_end": datetime.combine(end_date, datetime.min.time()).replace(tzinfo=UTC),
        }
