"""Three-level PII rule resolution with Redis caching.

Resolution priority: feature_tag > document_type > workspace
Merge strategy: more-specific level overrides entity config from less-specific level.
"""

import logging

from app.core.redis import delete_cache_pattern, get_cache, set_cache

logger = logging.getLogger(__name__)

# Redis cache TTL for resolved rules (5 minutes)
_RULES_TTL = 300

# Default rule when no configuration exists (BR-PII-03)
_DEFAULT_ENTITY_RULE = {
    "action": "detect_only",
    "strategy": "redact",
    "confidence_threshold": 0.5,
}


def _cache_key(workspace_id: int, level: str, scope: str | None = None) -> str:
    if scope:
        return f"ws:{workspace_id}:pii_rules:{level}:{scope}"
    return f"ws:{workspace_id}:pii_rules:{level}"


async def get_cached_rules(
    workspace_id: int, level: str, scope: str | None = None
) -> dict | None:
    key = _cache_key(workspace_id, level, scope)
    return await get_cache(key)


async def set_cached_rules(
    workspace_id: int, level: str, scope: str | None, rules: dict
) -> None:
    key = _cache_key(workspace_id, level, scope)
    await set_cache(key, rules, ttl=_RULES_TTL)


async def invalidate_workspace_rules(workspace_id: int) -> None:
    """Invalidate all cached PII rules for a workspace (call on any rule update)."""
    await delete_cache_pattern(f"ws:{workspace_id}:pii_rules:*")


async def resolve_effective_rules(
    workspace_id: int,
    document_type: str | None,
    feature_tag: str | None,
    db_rules_loader: "PIIRulesLoader",
) -> dict[str, dict]:
    """Resolve the effective entity rules for a request context.

    Merges three levels: workspace < document_type < feature_tag.
    Returns a dict of {entity_type: rule_config}.
    Returns default detect_only config when no rules are configured (BR-PII-03).
    """
    # Load workspace-level rules (base)
    ws_rules = await _load_level(workspace_id, "workspace", None, db_rules_loader)

    # Merge document_type level on top
    if document_type:
        dt_rules = await _load_level(workspace_id, "document_type", document_type, db_rules_loader)
        ws_rules.update(dt_rules)

    # Merge feature_tag level on top (highest priority)
    if feature_tag:
        ft_rules = await _load_level(workspace_id, "feature_tag", feature_tag, db_rules_loader)
        ws_rules.update(ft_rules)

    return ws_rules


async def _load_level(
    workspace_id: int,
    level: str,
    scope: str | None,
    loader: "PIIRulesLoader",
) -> dict[str, dict]:
    """Load rules for one level, trying cache first then DB."""
    cached = await get_cached_rules(workspace_id, level, scope)
    if cached is not None:
        return cached

    rules = await loader.load(workspace_id, level, scope)
    await set_cached_rules(workspace_id, level, scope, rules)
    return rules


class PIIRulesLoader:
    """Thin wrapper that loads raw entity_rules JSON from a PIIMaskingRule DB row."""

    def __init__(self, db: "AsyncSession") -> None:  # type: ignore[name-defined]  # noqa: F821
        self.db = db

    async def load(
        self, workspace_id: int, level: str, scope: str | None
    ) -> dict[str, dict]:
        from app.repositories.pii_masking_repo import PIIMaskingRepo

        repo = PIIMaskingRepo(self.db)
        rule = await repo.get_rules_by_level(workspace_id, level, scope)
        if rule is None or not rule.entity_rules:
            return {}
        # Ensure each entity entry is a plain dict
        return {k: v if isinstance(v, dict) else v.dict() for k, v in rule.entity_rules.items()}


def get_entity_rule(effective_rules: dict, entity_type: str) -> dict:
    """Return the rule for a specific entity type, falling back to the default."""
    return effective_rules.get(entity_type, _DEFAULT_ENTITY_RULE)
