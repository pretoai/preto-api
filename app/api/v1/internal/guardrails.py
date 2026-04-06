"""Internal content safety scan endpoint — consumed by preto-proxy.

No authentication required. Security is enforced at the network level
(VPC internal DNS; these paths are never exposed to the public internet).

On ANY exception, returns an unflagged result so the proxy always continues.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from pydantic import BaseModel

from app.services.injection_service import InjectionService
from app.services.toxicity_service import ToxicityService

router = APIRouter(prefix="/internal/guardrails", tags=["internal-guardrails"])
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────── Request / Response models


class ScanRequest(BaseModel):
    workspace_id: int
    text: str
    checks: list[str] = ["toxicity", "injection"]  # which checks to run
    blocked_topics: list[str] = []
    openai_api_key: str = ""  # workspace's stored OpenAI key (decrypted by caller)


class ToxicityDetail(BaseModel):
    flagged: bool
    categories: list[str]
    scores: dict[str, float]
    max_score: float
    max_category: str


class InjectionDetail(BaseModel):
    flagged: bool
    patterns_matched: list[str]
    blocked_topics_matched: list[str]
    confidence: float


class ScanDetails(BaseModel):
    toxicity: ToxicityDetail | None = None
    injection: InjectionDetail | None = None


class ScanResponse(BaseModel):
    flagged: bool
    categories: list[str]  # union of all flagged category strings
    details: ScanDetails


# ─────────────────────────────────────────── Endpoint


@router.post("/scan", response_model=ScanResponse)
async def scan_content(body: ScanRequest) -> ScanResponse:
    """Scan prompt text for toxicity and/or injection attacks.

    Returns unflagged on any exception (fail-open: proxy continues normally).
    """
    try:
        run_toxicity = "toxicity" in body.checks
        run_injection = "injection" in body.checks

        all_categories: list[str] = []
        toxicity_detail: ToxicityDetail | None = None
        injection_detail: InjectionDetail | None = None

        if run_toxicity:
            service = ToxicityService(openai_api_key=body.openai_api_key)
            result = await service.scan(body.text)
            toxicity_detail = ToxicityDetail(
                flagged=result.flagged,
                categories=result.categories,
                scores=result.scores,
                max_score=result.max_score,
                max_category=result.max_category,
            )
            if result.flagged:
                all_categories.extend(f"toxicity:{c}" for c in result.categories)

        if run_injection:
            inj_service = InjectionService(blocked_topics=body.blocked_topics)
            inj_result = inj_service.scan(body.text)
            injection_detail = InjectionDetail(
                flagged=inj_result.flagged,
                patterns_matched=inj_result.patterns_matched,
                blocked_topics_matched=inj_result.blocked_topics_matched,
                confidence=inj_result.confidence,
            )
            if inj_result.flagged:
                all_categories.extend(f"injection:{p}" for p in inj_result.patterns_matched)
                all_categories.extend(f"blocked_topic:{t}" for t in inj_result.blocked_topics_matched)

        return ScanResponse(
            flagged=bool(all_categories),
            categories=all_categories,
            details=ScanDetails(
                toxicity=toxicity_detail,
                injection=injection_detail,
            ),
        )

    except Exception as exc:
        logger.warning(
            "content safety scan error (workspace=%s): %s", body.workspace_id, exc
        )
        # Fail-open: return unflagged so proxy continues normally
        return ScanResponse(
            flagged=False,
            categories=[],
            details=ScanDetails(),
        )
