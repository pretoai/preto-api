"""YAML-backed recommendation configuration loader with dataclasses and caching.

Pricing data (per-token costs) now lives in PostgreSQL (model_pricing_registry),
synced from LiteLLM. This module loads only recommendation-specific config:
model tiers, downgrade paths, and embedding downgrades.

Default config file: preto-proxy/configs/recommendation_config.yaml
Override via RECOMMENDATION_CONFIG_PATH env var.
"""

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

# Default path: preto-api/app/core/pricing_config.py → preto-proxy/configs/recommendation_config.yaml
_DEFAULT_YAML_PATH = Path(
    os.environ.get("RECOMMENDATION_CONFIG_PATH", "")
) or (
    Path(__file__).parent.parent.parent.parent / "preto-proxy" / "configs" / "recommendation_config.yaml"
)


@dataclass(frozen=True)
class DowngradePath:
    from_model: str
    to_model: str
    savings_pct: int
    quality_note: str
    risk: str = "low"


@dataclass(frozen=True)
class EmbeddingDowngrade:
    from_model: str
    to_model: str
    savings_pct: int
    quality_note: str


@lru_cache(maxsize=1)
def _load_yaml(path: str) -> dict:
    """Load and cache raw YAML from disk."""
    try:
        import yaml  # type: ignore[import-untyped]

        p = Path(path)
        with p.open() as f:
            data = yaml.safe_load(f)
        logger.info("Loaded pricing config from %s", p.resolve())
        return data or {}
    except FileNotFoundError:
        logger.warning("recommendation_config.yaml not found at %s — recommendation rules disabled", path)
        return {}
    except Exception as exc:
        logger.warning("Failed to load recommendation_config.yaml (%s): %s", path, exc)
        return {}


def _get_data(override_path: str | None = None) -> dict:
    path = override_path or str(_DEFAULT_YAML_PATH)
    return _load_yaml(path)


def get_downgrade_paths(override_path: str | None = None) -> dict[str, list[DowngradePath]]:
    """Return downgrade paths keyed by provider name."""
    data = _get_data(override_path)
    raw = data.get("downgrade_paths", {})
    result: dict[str, list[DowngradePath]] = {}
    for provider, entries in raw.items():
        paths = []
        for entry in entries or []:
            paths.append(
                DowngradePath(
                    from_model=entry["from"],
                    to_model=entry["to"],
                    savings_pct=int(entry.get("savings_pct", 0)),
                    quality_note=entry.get("quality_note", ""),
                    risk=entry.get("risk", "low"),
                )
            )
        result[provider] = paths
    return result


def get_embedding_downgrades(override_path: str | None = None) -> dict[str, list[EmbeddingDowngrade]]:
    """Return embedding downgrade paths keyed by provider name."""
    data = _get_data(override_path)
    raw = data.get("embedding_downgrades", {})
    result: dict[str, list[EmbeddingDowngrade]] = {}
    for provider, entries in raw.items():
        upgrades = []
        for entry in entries or []:
            upgrades.append(
                EmbeddingDowngrade(
                    from_model=entry["from"],
                    to_model=entry["to"],
                    savings_pct=int(entry.get("savings_pct", 0)),
                    quality_note=entry.get("quality_note", ""),
                )
            )
        result[provider] = upgrades
    return result


def get_expensive_models(override_path: str | None = None) -> list[str]:
    """Return all model name prefixes with tier 'flagship' or 'mid' across all providers."""
    data = _get_data(override_path)
    providers = data.get("providers", {})
    expensive: list[str] = []
    for provider_data in providers.values():
        models = provider_data.get("models", {})
        for model_name, model_info in models.items():
            if isinstance(model_info, dict) and model_info.get("tier") in ("flagship", "mid"):
                expensive.append(model_name)
    return expensive
