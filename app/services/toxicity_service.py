"""Toxicity detection via OpenAI Moderation API.

Uses the free /v1/moderations endpoint — no additional cost per call.
Falls back gracefully when no OpenAI key is configured.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx

logger = logging.getLogger(__name__)

MODERATION_ENDPOINT = "https://api.openai.com/v1/moderations"

# All categories returned by the OpenAI Moderation API
MODERATION_CATEGORIES = [
    "hate",
    "hate/threatening",
    "harassment",
    "harassment/threatening",
    "self-harm",
    "self-harm/intent",
    "self-harm/instructions",
    "sexual",
    "sexual/minors",
    "violence",
    "violence/graphic",
]


@dataclass
class ToxicityResult:
    flagged: bool
    categories: list[str]  # categories that fired
    scores: dict[str, float]
    max_score: float
    max_category: str


class ToxicityService:
    """Calls OpenAI Moderation API to detect harmful content.

    Thread-safe; creates a fresh httpx client per call (stateless).
    Falls back silently when api_key is empty — returns unflagged result.
    """

    def __init__(self, openai_api_key: str, threshold: float = 0.7) -> None:
        self._api_key = openai_api_key
        self._threshold = threshold

    async def scan(self, text: str) -> ToxicityResult:
        """Scan text using OpenAI Moderation API.

        Returns an unflagged result if the API key is not configured,
        if the request fails, or if the response is malformed.
        """
        if not self._api_key or not text.strip():
            return ToxicityResult(
                flagged=False,
                categories=[],
                scores={},
                max_score=0.0,
                max_category="",
            )

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    MODERATION_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json={"input": text},
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            logger.warning("toxicity scan failed: %s", exc)
            return ToxicityResult(
                flagged=False,
                categories=[],
                scores={},
                max_score=0.0,
                max_category="",
            )

        try:
            result = data["results"][0]
            raw_scores: dict[str, float] = result.get("category_scores", {})
            fired_categories = [
                cat for cat, score in raw_scores.items() if score >= self._threshold
            ]
            max_cat = max(raw_scores, key=raw_scores.get) if raw_scores else ""
            max_score = raw_scores.get(max_cat, 0.0)
            return ToxicityResult(
                flagged=bool(fired_categories) or result.get("flagged", False),
                categories=fired_categories,
                scores=raw_scores,
                max_score=max_score,
                max_category=max_cat,
            )
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("toxicity response parse error: %s", exc)
            return ToxicityResult(
                flagged=False,
                categories=[],
                scores={},
                max_score=0.0,
                max_category="",
            )
