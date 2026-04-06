"""
LiteLLM pricing sync service.

Fetches https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json
(~2,600 model entries, MIT license) and upserts into model_pricing_registry.

Price unit conversion:
  LiteLLM stores prices as cost-per-token (e.g. 0.0000025 = $2.50/1M).
  The registry and preto-proxy use USD-per-1M-tokens.
  Conversion: registry_value = litellm_per_token_value × 1_000_000
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pricing import PricingSyncLog
from app.repositories.pricing_registry_repo import PricingRegistryRepo
from app.services.pricing_validator import validate_entries

logger = logging.getLogger(__name__)

LITELLM_URL = (
    "https://raw.githubusercontent.com/BerriAI/litellm/main/"
    "model_prices_and_context_window.json"
)
OPENROUTER_URL = "https://openrouter.ai/api/v1/models"

# LiteLLM provider → Preto normalized provider
_PROVIDER_MAP: dict[str, str] = {
    "openai": "openai",
    "text-completion-openai": "openai",
    "anthropic": "anthropic",
    "vertex_ai": "gemini",
    "vertex_ai-language-models": "gemini",
    "gemini": "gemini",           # Google AI Studio / Gemini API (canonical: "gemini")
    "gemini_ai": "gemini",        # LiteLLM alias variant
    "bedrock": "bedrock",
    "bedrock_converse": "bedrock",
    "azure": "azure",
    "azure_ai": "azure",
    "groq": "groq",
    "together_ai": "together",
    "fireworks_ai": "fireworks",
    "deepseek": "deepseek",
    "mistral": "mistral",
    "cohere": "cohere",
    "cohere_chat": "cohere",
    "nvidia_nim": "nvidia",
    "replicate": "replicate",
    "perplexity": "perplexity",
    "ai21": "ai21",
    "huggingface": "huggingface",
    "sagemaker": "sagemaker",
    "watsonx": "watsonx",
    "anyscale": "anyscale",
    "ollama": "ollama",
    "elevenlabs": "elevenlabs",
    "deepgram": "deepgram",
}


def _normalize_provider(litellm_provider: str) -> str:
    return _PROVIDER_MAP.get(litellm_provider, litellm_provider or "unknown")


# Gap 3.2: Gemini context-length tiered pricing.
# LiteLLM does not include tiered pricing, so this is maintained as a static map.
# Input/output rates are USD per 1M tokens (matching registry convention).
_GEMINI_TIERED_PRICING: dict[str, dict] = {
    "gemini-2.5-pro": {
        "threshold": 200_000,
        "long_input_per_m": 2.50,
        "long_output_per_m": 20.00,
    },
    "gemini-2.5-flash": {
        "threshold": 200_000,
        "long_input_per_m": 0.60,
        "long_output_per_m": 5.00,
    },
    "gemini-3-pro-preview": {
        "threshold": 200_000,
        "long_input_per_m": 4.00,
        "long_output_per_m": 24.00,
    },
    "gemini-3-flash-preview": {
        "threshold": 200_000,
        "long_input_per_m": 1.00,
        "long_output_per_m": 6.00,
    },
    # gemini-2.5-flash-lite: intentionally absent — no tiering (AC-4)
}


def _apply_gemini_tiered_pricing(model_name: str, entry: dict) -> dict:
    """
    Populate long_context_* fields for Gemini models that have context-length tiering.
    Prefix-matches so versioned names (gemini-2.5-flash-001) are covered.
    """
    for prefix, tiers in _GEMINI_TIERED_PRICING.items():
        if model_name.startswith(prefix):
            entry["long_context_input_cost_per_m"] = tiers["long_input_per_m"]
            entry["long_context_output_cost_per_m"] = tiers["long_output_per_m"]
            entry["long_context_threshold_tokens"] = tiers["threshold"]
            break
    return entry


def _model_name_from_key(litellm_key: str, litellm_provider: str) -> str:
    """
    Derive a clean model name from the LiteLLM key.

    LiteLLM keys follow different patterns:
    - "gpt-4o"  (OpenAI, no prefix)
    - "anthropic/claude-sonnet-4-5-20250929"  (prefixed)
    - "vertex_ai/gemini-pro"  (prefixed)
    """
    if "/" in litellm_key:
        # Strip the provider prefix; keep everything after the first "/"
        return litellm_key.split("/", 1)[1]
    return litellm_key


def _map_entry(litellm_key: str, raw: dict[str, Any]) -> dict[str, Any] | None:
    """
    Map a single LiteLLM JSON entry to a registry row dict.

    Returns None if the entry should be skipped (e.g. no usable pricing).
    """
    # Skip the sample_spec documentation entry
    if litellm_key == "sample_spec":
        return None

    litellm_provider: str = raw.get("litellm_provider", "")
    provider = _normalize_provider(litellm_provider)

    # Skip entries where both token prices are absent — e.g. pure metadata stubs
    input_per_token = raw.get("input_cost_per_token")
    output_per_token = raw.get("output_cost_per_token")
    char_per_char = raw.get("input_cost_per_character")  # TTS models

    has_token_pricing = input_per_token is not None or output_per_token is not None
    has_char_pricing = char_per_char is not None

    if not has_token_pricing and not has_char_pricing:
        return None

    # Convert per-token → per-1M  (LiteLLM stores per-token, registry stores per-1M)
    def _per_m(v: float | None) -> float | None:
        if v is None:
            return None
        return float(v) * 1_000_000

    model_name = _model_name_from_key(litellm_key, litellm_provider)
    entry = {
        "litellm_key": litellm_key,
        "provider": provider,
        "model_name": model_name,
        "input_price_per_m": _per_m(input_per_token) or 0.0,
        "output_price_per_m": _per_m(output_per_token) or 0.0,
        "char_price_per_m": _per_m(char_per_char),
        "context_window": raw.get("max_input_tokens") or raw.get("max_tokens"),
        "max_output_tokens": raw.get("max_output_tokens") or raw.get("max_tokens"),
        "supports_function_calling": bool(raw.get("supports_function_calling", False)),
        "supports_vision": bool(raw.get("supports_vision", False)),
        "supports_streaming": bool(raw.get("supports_streaming", True)),
        "supports_response_schema": bool(raw.get("supports_response_schema", False)),
        "supports_reasoning": bool(raw.get("supports_reasoning", False)),
        "supports_prompt_caching": bool(raw.get("supports_prompt_caching", False)),
        "source_url": raw.get("source"),
        "litellm_raw": raw,
    }
    # Gap 3.2: Apply Gemini long-context tiered pricing if applicable
    if provider == "gemini":
        entry = _apply_gemini_tiered_pricing(model_name, entry)
    return entry


class PricingSyncService:
    """Orchestrates LiteLLM sync and OpenRouter validation."""

    def __init__(self, repo: PricingRegistryRepo | None = None) -> None:
        self._repo = repo or PricingRegistryRepo()

    # ── LiteLLM full sync ───────────────────────────────────────────────────

    async def sync_from_litellm(self, db: AsyncSession) -> PricingSyncLog:
        """
        Fetch LiteLLM JSON, parse, validate, and upsert into model_pricing_registry.

        Uses If-None-Match conditional GET based on the ETag from the last sync log.
        Returns the completed PricingSyncLog row.
        """
        log = await self._repo.create_sync_log(db, "litellm_sync")

        try:
            # Retrieve the ETag from the most recent successful sync
            last_log = await self._repo.get_last_sync(db, "litellm_sync")
            last_etag = last_log.source_etag if (last_log and last_log.status == "success") else None

            headers: dict[str, str] = {}
            if last_etag:
                headers["If-None-Match"] = last_etag

            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(LITELLM_URL, headers=headers)

            if response.status_code == 304:
                logger.info("pricing_sync: LiteLLM registry unchanged (304), skipping upsert")
                await self._repo.finish_sync_log(
                    db, log.id, "success",
                    source_etag=last_etag,
                )
                return log

            response.raise_for_status()
            data: dict[str, Any] = response.json()
            new_etag = response.headers.get("ETag") or response.headers.get("etag")

        except httpx.TransportError as exc:
            # Transient network failure — Celery will retry; log at warning to avoid Sentry noise
            logger.warning("pricing_sync: failed to fetch LiteLLM JSON (network): %s", exc)
            await self._repo.finish_sync_log(
                db, log.id, "failed", error_message=str(exc)
            )
            raise
        except Exception as exc:
            logger.error("pricing_sync: failed to fetch LiteLLM JSON: %s", exc)
            await self._repo.finish_sync_log(
                db, log.id, "failed", error_message=str(exc)
            )
            raise

        # Parse and map entries
        raw_entries: list[dict[str, Any]] = []
        for litellm_key, raw in data.items():
            if not isinstance(raw, dict):
                continue
            mapped = _map_entry(litellm_key, raw)
            if mapped is not None:
                raw_entries.append(mapped)

        logger.info("pricing_sync: parsed %d usable entries from LiteLLM JSON", len(raw_entries))

        # Validate before upsert
        validation = validate_entries(raw_entries)
        if validation.rejected:
            logger.warning(
                "pricing_sync: rejected %d entries during validation",
                len(validation.rejected),
            )

        # Upsert valid entries
        try:
            added, updated, unchanged = await self._repo.upsert_from_litellm(
                db, validation.valid
            )
        except Exception as exc:
            logger.error("pricing_sync: upsert failed: %s", exc)
            await self._repo.finish_sync_log(
                db, log.id, "failed", error_message=str(exc)
            )
            raise

        logger.info(
            "pricing_sync: upsert complete — added=%d updated=%d unchanged=%d",
            added, updated, unchanged,
        )

        status = "partial" if validation.rejected else "success"
        await self._repo.finish_sync_log(
            db, log.id, status,
            added=added,
            updated=updated,
            unchanged=unchanged,
            source_etag=new_etag,
        )
        return log

    # ── OpenRouter validation ───────────────────────────────────────────────

    async def validate_against_openrouter(self, db: AsyncSession) -> PricingSyncLog:
        """
        Fetch OpenRouter model catalog and cross-check prices against the registry.

        Discrepancies > 10% are logged as warnings.
        Discrepancies > 50% are logged as errors.
        Prices are NEVER auto-corrected — only flagged for human review.
        """
        log = await self._repo.create_sync_log(db, "openrouter_validation")

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(OPENROUTER_URL)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.warning(
                "pricing_sync: OpenRouter validation fetch failed (non-fatal): %s", exc
            )
            await self._repo.finish_sync_log(
                db, log.id, "failed", error_message=str(exc)
            )
            return log

        # Build OpenRouter price map: "openai/gpt-4o" → (prompt_per_token, completion_per_token)
        or_prices: dict[str, tuple[float, float]] = {}
        for model in data.get("data", []):
            model_id = model.get("id", "")
            pricing = model.get("pricing", {})
            try:
                prompt = float(pricing.get("prompt", 0) or 0)
                completion = float(pricing.get("completion", 0) or 0)
                or_prices[model_id] = (prompt, completion)
            except (TypeError, ValueError):
                continue

        # Load our registry for comparison
        all_entries = await self._repo.get_all_effective(db)
        discrepancies = 0

        for entry in all_entries:
            # OpenRouter key format: "provider/model_name"
            or_key = f"{entry['provider']}/{entry['model_name']}"
            if or_key not in or_prices:
                continue

            or_input_per_token, or_output_per_token = or_prices[or_key]
            # Convert our per-1M to per-token for comparison
            our_input_per_token = entry["input_price_per_m"] / 1_000_000
            our_output_per_token = entry["output_price_per_m"] / 1_000_000

            for label, ours, theirs in (
                ("input", our_input_per_token, or_input_per_token),
                ("output", our_output_per_token, or_output_per_token),
            ):
                if theirs == 0 or ours == 0:
                    continue
                diff_pct = abs(ours - theirs) / theirs * 100
                if diff_pct > 50:
                    logger.error(
                        "MAJOR price discrepancy for %s/%s [%s]: "
                        "registry=%.8f openrouter=%.8f diff=%.1f%% — MANUAL REVIEW REQUIRED",
                        entry["provider"], entry["model_name"], label,
                        ours, theirs, diff_pct,
                    )
                    discrepancies += 1
                elif diff_pct > 10:
                    logger.warning(
                        "Price discrepancy for %s/%s [%s]: "
                        "registry=%.8f openrouter=%.8f diff=%.1f%%",
                        entry["provider"], entry["model_name"], label,
                        ours, theirs, diff_pct,
                    )
                    discrepancies += 1

        status = "success"
        error_msg = f"{discrepancies} discrepancies found" if discrepancies else None
        await self._repo.finish_sync_log(
            db, log.id, status, error_message=error_msg
        )
        logger.info(
            "pricing_sync: OpenRouter validation complete — %d discrepancies across %d models",
            discrepancies, len(all_entries),
        )
        return log
