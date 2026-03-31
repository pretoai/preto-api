"""Validation logic for pricing entries before they are upserted into the registry."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# Price sanity bounds (USD per 1M tokens)
_MAX_PRICE_PER_M = 10_000_000.0   # $10M/1M tokens → almost certainly a unit error
_MAX_CONTEXT_WINDOW = 10_000_000  # 10M tokens


@dataclass
class ValidationResult:
    valid: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_entries(entries: list[dict[str, Any]]) -> ValidationResult:
    """
    Validate a batch of registry entries before upsert.

    Rules:
    - Reject negative prices
    - Reject prices > $10M/1M tokens (likely per-token vs per-1M unit error)
    - Reject context_window > 10M tokens
    - Warn on zero price (may be valid for free/embedding models)
    """
    result = ValidationResult()

    for entry in entries:
        key = entry.get("litellm_key", "<unknown>")
        reject = False

        for price_field in ("input_price_per_m", "output_price_per_m", "char_price_per_m"):
            val = entry.get(price_field)
            if val is None:
                continue
            if val < 0:
                result.rejected.append(entry)
                result.warnings.append(
                    f"Rejected {key}: {price_field}={val} is negative."
                )
                reject = True
                break
            if val > _MAX_PRICE_PER_M:
                result.rejected.append(entry)
                result.warnings.append(
                    f"Rejected {key}: {price_field}={val} exceeds sanity limit "
                    f"({_MAX_PRICE_PER_M}). Possible per-token vs per-1M confusion."
                )
                reject = True
                break
            if val == 0.0:
                result.warnings.append(
                    f"Warning {key}: {price_field}=0. May be intentional (free tier)."
                )

        if reject:
            continue

        ctx = entry.get("context_window")
        if ctx is not None and ctx > _MAX_CONTEXT_WINDOW:
            result.rejected.append(entry)
            result.warnings.append(
                f"Rejected {key}: context_window={ctx} exceeds sanity limit "
                f"({_MAX_CONTEXT_WINDOW})."
            )
            continue

        result.valid.append(entry)

    if result.rejected:
        logger.warning(
            "pricing_validator: rejected %d / %d entries",
            len(result.rejected),
            len(entries),
        )
    for w in result.warnings:
        logger.warning(w)

    return result
