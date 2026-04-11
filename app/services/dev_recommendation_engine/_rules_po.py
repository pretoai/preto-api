"""Plan Optimization rules — P1 nightly (DR-PO-01..02, spec TBD — stubs)."""
from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING, Any

from app.models.dev_recommendation_rule import DevRecommendationRule

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class _PORulesMixin:
    """Plan Optimization detection rules (DR-PO-01..02 — spec pending, returning empty)."""

    db: AsyncSession
    _active_session_ids: list[str]

    def _session_id_filter(self) -> str: ...
    def _make_rec(self, rule: DevRecommendationRule, **kwargs: Any) -> dict[str, Any]: ...

    async def _detect_po_plan_underuse(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PO-01 (nightly): Plan Optimization rule 1 — spec TBD."""
        logger.debug("PO-01 not yet implemented (spec pending)")
        return []

    async def _detect_po_plan_inefficiency(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        rule_map: dict[str, DevRecommendationRule],
    ) -> list[dict[str, Any]]:
        """DR-PO-02 (nightly): Plan Optimization rule 2 — spec TBD."""
        logger.debug("PO-02 not yet implemented (spec pending)")
        return []
