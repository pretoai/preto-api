"""Application constants and enums."""

import os
from enum import StrEnum
from typing import Any

# ---------------------------------------------------------------------------
# Developer rule engine configuration (Step 4)
# ---------------------------------------------------------------------------

DEVELOPER_RULE_CONFIG = {
    # Minimum raw events before any rule fires (avoids noise on new users)
    "min_events_for_rules": 20,
    # Minimum sessions before nightly/weekly rules fire
    "min_sessions_for_weekly_rules": 5,
    # Context Management thresholds
    "context_bloat_threshold_pct": 80,
    "long_session_threshold_turns": 20,
    "no_compact_min_turns": 15,
    "no_compact_context_pct": 60,
    "multi_task_dir_threshold": 3,
    "expensive_tool_output_tokens": 5000,
    "subagent_underuse_min_files": 10,
    "auto_compaction_repeated_sessions": 3,
    # File Analysis thresholds
    "redundant_read_threshold": 3,
    "full_file_input_output_ratio": 10,
    "full_file_max_output_tokens": 2000,
    "codebase_scan_min_reads": 10,
    "codebase_scan_max_writes": 3,
    "unscoped_min_file_events": 15,
    "large_log_token_threshold": 10000,
    "startup_context_high_threshold": 8000,
    "startup_context_ratio": 3.0,
    # Peak Hours thresholds (UTC)
    "peak_hours_utc_start": 12,   # 5am PT
    "peak_hours_utc_end": 18,     # 11am PT
    "peak_usage_threshold_pct": 60,
    "peak_cache_rebuild_write_tokens": 5000,
    "peak_cache_rebuild_read_tokens": 1000,
    "cache_rate_drop_threshold_pct": 20,
    # Billing / Account thresholds
    "api_billing_event_pct_threshold": 80,
    "stale_key_billing_pct": 95,
}

# ---------------------------------------------------------------------------
# Feature flags — override via environment variables
# ---------------------------------------------------------------------------

FEATURE_DEVELOPER_TELEMETRY = os.getenv("PRETO_FEATURE_DEVELOPER_TELEMETRY", "true") == "true"
FEATURE_DEVELOPER_DASHBOARD = os.getenv("PRETO_FEATURE_DEVELOPER_DASHBOARD", "true") == "true"
FEATURE_DEVELOPER_RECOMMENDATIONS = os.getenv("PRETO_FEATURE_DEVELOPER_RECOMMENDATIONS", "true") == "true"
FEATURE_DEVELOPER_DIGEST = os.getenv("PRETO_FEATURE_DEVELOPER_DIGEST", "true") == "true"
FEATURE_SESSION_END_RULES = os.getenv("PRETO_FEATURE_SESSION_END_RULES", "true") == "true"


class PlanTier(StrEnum):
    """Subscription plan tiers."""

    FREE = "free"
    PRO = "pro"
    BUSINESS = "business"
    SCALE = "scale"


class BudgetEnforcementMode(StrEnum):
    """Budget enforcement modes."""

    NONE = "none"      # No enforcement
    SOFT = "soft"      # Warn but allow
    HARD = "hard"      # Block with 429


class RoutingMode(StrEnum):
    """Auto-routing modes."""

    DISABLED = "disabled"
    RULE_BASED = "rule_based"
    ML_ASSISTED = "ml_assisted"


class WorkspaceRole(StrEnum):
    """Workspace member roles."""

    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class InviteStatus(StrEnum):
    """Invite statuses."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    EXPIRED = "expired"
    REVOKED = "revoked"


class RecommendationType(StrEnum):
    """Recommendation types."""

    MODEL_DOWNGRADE = "model_downgrade"
    DUPLICATE_CACHING = "duplicate_caching"
    RATE_LIMIT_WASTE = "rate_limit_waste"
    CHEAPER_EMBEDDINGS = "cheaper_embeddings"
    PROMPT_OPTIMIZATION = "prompt_optimization"
    RETRY_STORM = "retry_storm"
    TOKEN_WASTE = "token_waste"
    OFF_PEAK_BATCH = "off_peak_batch"
    MODEL_VERSION_LAG = "model_version_lag"
    CONTEXT_WINDOW_WASTE = "context_window_waste"
    STREAMING_WASTE = "streaming_waste"
    CROSS_PROVIDER_SAVINGS = "cross_provider_savings"
    PROMPT_TEMPLATE_DEDUP = "prompt_template_dedup"
    EMBEDDING_DIMENSION_REDUCTION = "embedding_dimension_reduction"
    SEMANTIC_CACHING = "semantic_caching"
    CONTEXT_STUFFING = "context_stuffing"
    TTS_MODEL_DOWNGRADE = "tts_model_downgrade"
    TTS_DUPLICATE = "tts_duplicate"
    AGENT_RUN_ANOMALY = "agent_run_anomaly"

    # Gemini-specific rules (rules 20-24)
    GEMINI_FLASH_LITE_DOWNGRADE = "gemini_flash_lite_downgrade"
    GEMINI_BATCH_API_OPPORTUNITY = "gemini_batch_api_opportunity"
    GEMINI_THINKING_TOKEN_WASTE = "gemini_thinking_token_waste"
    GEMINI_CONTEXT_CACHING_SIGNAL = "gemini_context_caching_signal"

    # Gap 3.2: Rule 24 — Gemini long-context cost alert
    GEMINI_LONG_CONTEXT_COST = "gemini_long_context_cost"


class RecommendationStatus(StrEnum):
    """Recommendation statuses."""

    ACTIVE = "active"
    IMPLEMENTED = "implemented"
    DISMISSED = "dismissed"
    SNOOZED = "snoozed"
    EXPIRED = "expired"


class AlertType(StrEnum):
    """Alert types."""

    BUDGET_THRESHOLD = "budget_threshold"
    MODEL_BUDGET_THRESHOLD = "model_budget_threshold"
    COST_SPIKE = "cost_spike"
    DAILY_SUMMARY = "daily_summary"
    ERROR_RATE = "error_rate"
    PREDICTIVE_BUDGET = "predictive_budget"


class AlertChannel(StrEnum):
    """Alert notification channels."""

    EMAIL = "email"
    SLACK = "slack"
    WEBHOOK = "webhook"


class AlertSeverity(StrEnum):
    """Alert severity levels."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class ProviderKeyType(StrEnum):
    """Third-party provider API key types."""

    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"
    COHERE = "cohere"
    ELEVENLABS = "elevenlabs"
    DEEPGRAM = "deepgram"
    CUSTOM = "custom"


class DataExportFormat(StrEnum):
    """Data export formats."""

    JSON = "json"
    CSV = "csv"


# Plan Limits
PLAN_LIMITS = {
    PlanTier.FREE: {
        "max_requests_per_month": 10_000,
        "max_team_members": 1,
        "max_workspaces": 1,
        "alert_channels": [AlertChannel.EMAIL],
        "data_retention_days": 30,
        "recommendation_types": [
            RecommendationType.MODEL_DOWNGRADE,
        ],
        "features": {
            "custom_provider_keys": False,
            "advanced_analytics": False,
            "priority_support": False,
            "sso": False,
        },
    },
    PlanTier.PRO: {
        "max_requests_per_month": 250_000,
        "max_team_members": 5,
        "max_workspaces": 3,
        "alert_channels": [AlertChannel.EMAIL, AlertChannel.SLACK],
        "data_retention_days": 90,
        "recommendation_types": [
            RecommendationType.MODEL_DOWNGRADE,
            RecommendationType.DUPLICATE_CACHING,
            RecommendationType.PROMPT_OPTIMIZATION,
        ],
        "features": {
            "custom_provider_keys": True,
            "advanced_analytics": True,
            "priority_support": False,
            "sso": False,
        },
    },
    PlanTier.BUSINESS: {
        "max_requests_per_month": -1,  # Unlimited
        "max_team_members": -1,  # Unlimited
        "max_workspaces": -1,  # Unlimited
        "alert_channels": [AlertChannel.EMAIL, AlertChannel.SLACK, AlertChannel.WEBHOOK],
        "data_retention_days": 365,
        "recommendation_types": [
            RecommendationType.MODEL_DOWNGRADE,
            RecommendationType.DUPLICATE_CACHING,
            RecommendationType.PROMPT_OPTIMIZATION,
            RecommendationType.CHEAPER_EMBEDDINGS,
        ],
        "features": {
            "custom_provider_keys": True,
            "advanced_analytics": True,
            "priority_support": True,
            "sso": True,
        },
    },
    PlanTier.SCALE: {
        "max_requests_per_month": 10_000_000,
        "max_team_members": -1,  # Unlimited
        "max_workspaces": -1,  # Unlimited
        "alert_channels": [AlertChannel.EMAIL, AlertChannel.SLACK, AlertChannel.WEBHOOK],
        "data_retention_days": 730,  # 2 years
        "recommendation_types": [
            RecommendationType.MODEL_DOWNGRADE,
            RecommendationType.DUPLICATE_CACHING,
            RecommendationType.RATE_LIMIT_WASTE,
            RecommendationType.CHEAPER_EMBEDDINGS,
            RecommendationType.PROMPT_OPTIMIZATION,
            RecommendationType.RETRY_STORM,
            RecommendationType.TOKEN_WASTE,
            RecommendationType.OFF_PEAK_BATCH,
            RecommendationType.MODEL_VERSION_LAG,
            RecommendationType.CONTEXT_WINDOW_WASTE,
            RecommendationType.STREAMING_WASTE,
            RecommendationType.CROSS_PROVIDER_SAVINGS,
            RecommendationType.PROMPT_TEMPLATE_DEDUP,
            RecommendationType.EMBEDDING_DIMENSION_REDUCTION,
            RecommendationType.SEMANTIC_CACHING,
            RecommendationType.CONTEXT_STUFFING,
            RecommendationType.TTS_MODEL_DOWNGRADE,
            RecommendationType.TTS_DUPLICATE,
            RecommendationType.AGENT_RUN_ANOMALY,
        ],
        "features": {
            "custom_provider_keys": True,
            "advanced_analytics": True,
            "priority_support": True,
            "sso": True,
            "auto_routing": True,
            "hard_budget_enforcement": True,
            "chargeback_reports": True,
            "webhooks": "all",
        },
    },
}


# Role Permissions
ROLE_PERMISSIONS = {
    WorkspaceRole.OWNER: [
        "workspace:delete",
        "workspace:update",
        "workspace:read",
        "member:invite",
        "member:remove",
        "member:update_role",
        "team:read",
        "team:write",
        "team:owner",
        "settings:update",
        "settings:read",
        "billing:update",
        "billing:read",
        "keys:read",
        "keys:write",
        "keys:decrypt",
        "api_key:create",
        "api_key:delete",
        "provider_key:create",
        "provider_key:delete",
        "alert:create",
        "alert:update",
        "alert:delete",
        "alert:read",
        "recommendation:update",
        "recommendation:read",
        "logs:read",
        "analytics:read",
        "notifications:read",
        "notifications:write",
    ],
    WorkspaceRole.ADMIN: [
        "workspace:update",
        "workspace:read",
        "member:invite",
        "member:remove",
        "team:read",
        "team:write",
        "settings:update",
        "settings:read",
        "keys:read",
        "keys:write",
        "keys:decrypt",
        "api_key:create",
        "api_key:delete",
        "provider_key:create",
        "provider_key:delete",
        "alert:create",
        "alert:update",
        "alert:delete",
        "alert:read",
        "recommendation:update",
        "recommendation:read",
        "logs:read",
        "analytics:read",
        "notifications:read",
        "notifications:write",
    ],
    WorkspaceRole.MEMBER: [
        "workspace:read",
        "team:read",
        "settings:read",
        "keys:read",
        "keys:write",
        "api_key:create",
        "api_key:delete",
        "alert:create",
        "alert:update",
        "alert:delete",
        "alert:read",
        "recommendation:update",
        "recommendation:read",
        "logs:read",
        "analytics:read",
        "notifications:read",
        "notifications:write",
    ],
    WorkspaceRole.VIEWER: [
        "workspace:read",
        "team:read",
        "settings:read",
        "keys:read",
        "alert:read",
        "recommendation:read",
        "logs:read",
        "analytics:read",
        "notifications:read",
        "notifications:write",
    ],
}


def has_permission(role: WorkspaceRole, permission: str) -> bool:
    """
    Check if role has permission.

    Args:
        role: Workspace role
        permission: Permission string (e.g., "workspace:delete")

    Returns:
        True if role has permission
    """
    return permission in ROLE_PERMISSIONS.get(role, [])


def get_plan_limit(plan: PlanTier, limit_key: str) -> Any:
    """
    Get plan limit value.

    Args:
        plan: Plan tier
        limit_key: Limit key (e.g., "max_team_members")

    Returns:
        Limit value or None
    """
    return PLAN_LIMITS.get(plan, {}).get(limit_key)


def can_use_alert_channel(plan: PlanTier, channel: AlertChannel) -> bool:
    """
    Check if plan can use alert channel.

    Args:
        plan: Plan tier
        channel: Alert channel

    Returns:
        True if plan can use channel
    """
    allowed_channels = PLAN_LIMITS.get(plan, {}).get("alert_channels", [])
    return channel in allowed_channels
