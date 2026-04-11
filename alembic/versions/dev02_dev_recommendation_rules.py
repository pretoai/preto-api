"""add dev_recommendation_rules table with P0 rule seeds

Revision ID: dev02_dev_recommendation_rules
Revises: dev01_developer_profiles
Create Date: 2026-04-11

Static catalog of developer-intelligence recommendation rules. P0 rules (29) are
seeded active. P1-P3 rule stubs are seeded with is_active=false so the detection
framework exists but they won't fire until explicitly enabled.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "dev02_dev_recommendation_rules"
down_revision = "dev01_developer_profiles"
branch_labels = None
depends_on = None

# ---------------------------------------------------------------------------
# P0 rule definitions — seeded active (is_active=true)
# ---------------------------------------------------------------------------
P0_RULES = [
    # ── Cost rules (8) ──────────────────────────────────────────────────────
    {
        "rule_code": "DR-P0-C01",
        "priority": 0,
        "category": "cost",
        "title": "Session cost spike detected",
        "description": "A single session cost more than 3× your 7-day median session cost for this tool.",
        "threshold_config": {"spike_multiplier": 3.0, "min_sessions": 5},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-C02",
        "priority": 0,
        "category": "cost",
        "title": "Cache write tokens not being reused",
        "description": "More than 60% of your tokens are cache writes, but cache reads are below 20%. "
                       "You are paying to build a cache prefix that is never read.",
        "threshold_config": {"min_cache_write_pct": 0.60, "max_cache_read_pct": 0.20},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-C03",
        "priority": 0,
        "category": "cost",
        "title": "Context accumulates without cache benefit",
        "description": "Context window usage grows monotonically across turns but cache read tokens remain near zero.",
        "threshold_config": {"min_turns": 10, "max_cache_read_ratio": 0.05},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-C04",
        "priority": 0,
        "category": "cost",
        "title": "Plan may be over-provisioned",
        "description": "You are on Max20 but your daily concurrent session peak never exceeds 3. "
                       "Max5 may be sufficient.",
        "threshold_config": {"max_concurrent_sessions": 3, "lookback_days": 30},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-C05",
        "priority": 0,
        "category": "cost",
        "title": "API key billing costs more than a subscription",
        "description": "Your API-key spend this month would be covered by a Claude subscription at lower cost.",
        "threshold_config": {"subscription_monthly_usd": 20.0},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-C06",
        "priority": 0,
        "category": "cost",
        "title": "Redundant work across two tools",
        "description": "Similar tasks appear in both Claude Code and Aider sessions this week, "
                       "suggesting duplicate effort.",
        "threshold_config": {"min_shared_files": 3},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-C07",
        "priority": 0,
        "category": "cost",
        "title": "Long sessions with very short responses",
        "description": "Sessions with more than 100 turns average fewer than 10 completion tokens per turn. "
                       "Excessive back-and-forth inflates input token costs.",
        "threshold_config": {"min_turns": 100, "max_avg_completion_tokens": 10},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-C08",
        "priority": 0,
        "category": "cost",
        "title": "Uniform usage pattern — consider off-peak batching",
        "description": "Your sessions are spread evenly across all 24 hours. "
                       "Non-interactive tasks could be batched during off-peak hours for potential quota benefits.",
        "threshold_config": {"max_hourly_variance": 0.15},
        "is_active": True,
    },

    # ── Quota / productivity rules (8) ───────────────────────────────────────
    {
        "rule_code": "DR-P0-Q01",
        "priority": 0,
        "category": "quota",
        "title": "On track to exhaust quota before billing period ends",
        "description": "At your current burn rate, your estimated monthly quota will run out before the month ends.",
        "threshold_config": {"days_remaining_threshold": 7},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-Q02",
        "priority": 0,
        "category": "quota",
        "title": "Today's spend is 2× your daily average",
        "description": "Today you have used more than twice your 30-day daily average. "
                       "An unusually expensive session may be the cause.",
        "threshold_config": {"spike_multiplier": 2.0, "lookback_days": 30},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-Q03",
        "priority": 0,
        "category": "quota",
        "title": "Over 40% of weekly usage on weekends",
        "description": "More than 40% of this week's subscription credits were used on the weekend. "
                       "Subscription quotas reset weekly — weekend usage competes with the next work week.",
        "threshold_config": {"max_weekend_pct": 0.40},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-Q04",
        "priority": 0,
        "category": "quota",
        "title": "Max20 plan significantly under-used",
        "description": "Over the past 30 days you have consistently used less than 10% of your Max20 quota. "
                       "Downgrading to Max5 would save ~$150/month.",
        "threshold_config": {"max_utilization_pct": 0.10, "lookback_days": 30},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-Q05",
        "priority": 0,
        "category": "quota",
        "title": "Rate limit errors detected",
        "description": "HTTP 429 errors were recorded in your daemon sessions. "
                       "You may be hitting API rate limits during peak usage periods.",
        "threshold_config": {"min_429_count": 3},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-Q06",
        "priority": 0,
        "category": "quota",
        "title": "Context window under-utilized on expensive model",
        "description": "Average context utilization is below 15% on a model priced above $3/M tokens. "
                       "A smaller, cheaper model may handle your workload.",
        "threshold_config": {"max_context_utilization_pct": 0.15, "min_model_price_per_m": 3.0},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-Q07",
        "priority": 0,
        "category": "quota",
        "title": "High files-read count with declining output",
        "description": "The number of files read per session is growing while completion tokens are shrinking. "
                       "You may be loading more context than Claude can use effectively.",
        "threshold_config": {"min_sessions": 5},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-Q08",
        "priority": 0,
        "category": "quota",
        "title": "High session abandonment rate",
        "description": "More than 30% of your sessions end with fewer than 3 turns and no files written. "
                       "These planning sessions cost credits without producing output.",
        "threshold_config": {"max_turns": 3, "min_abandonment_rate": 0.30},
        "is_active": True,
    },

    # ── Session pattern rules (7) ─────────────────────────────────────────────
    {
        "rule_code": "DR-P0-S01",
        "priority": 0,
        "category": "session",
        "title": "Session restart loop detected",
        "description": "Multiple short sessions started within 5 minutes of each other on the same project files. "
                       "Starting fresh sessions repeatedly rebuilds context from scratch each time.",
        "threshold_config": {"gap_minutes": 5, "min_occurrences": 3},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-S02",
        "priority": 0,
        "category": "session",
        "title": "Frequent context resets mid-session",
        "description": "Context tokens drop to near-zero multiple times within a single session. "
                       "Over-use of /compact or /clear discards cache value that took credits to build.",
        "threshold_config": {"min_resets": 3, "reset_threshold_pct": 0.20},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-S03",
        "priority": 0,
        "category": "session",
        "title": "More than 70% of sessions during peak hours",
        "description": "Over 70% of your Claude Code sessions happen between 09:00–11:00 UTC, "
                       "when subscription quotas experience the highest contention.",
        "threshold_config": {"peak_start_hour": 9, "peak_end_hour": 11, "max_peak_pct": 0.70},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-S04",
        "priority": 0,
        "category": "session",
        "title": "100% single-tool dependency",
        "description": "All sessions for the past 30 days use only one tool. "
                       "If that tool has an outage or billing interruption you have no fallback.",
        "threshold_config": {"lookback_days": 30},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-S05",
        "priority": 0,
        "category": "session",
        "title": "Task complexity suggests a more capable model",
        "description": "All sessions use Claude Haiku or GPT-4o-mini, but average output length and "
                       "file edit counts suggest tasks that would benefit from a more capable model.",
        "threshold_config": {"min_avg_output_tokens": 500, "min_avg_files_written": 2},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-S06",
        "priority": 0,
        "category": "session",
        "title": "Aider sessions read many files but write few",
        "description": "Aider sessions average more than 50 files read but fewer than 5 files written. "
                       "Architect mode or a tighter file selection could reduce context overhead.",
        "threshold_config": {"min_files_read": 50, "max_files_written": 5},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-S07",
        "priority": 0,
        "category": "session",
        "title": "Same files re-read across multiple sessions",
        "description": "The same files appear in the files_read list across more than 3 sessions. "
                       "These are prime candidates for persistent context or a project-level system prompt.",
        "threshold_config": {"min_sessions_with_file": 3},
        "is_active": True,
    },

    # ── Cache rules (6) ──────────────────────────────────────────────────────
    {
        "rule_code": "DR-P0-CA01",
        "priority": 0,
        "category": "cache",
        "title": "Prompt cache not being read after writes",
        "description": "Sessions write cache tokens but subsequent turns do not read from cache. "
                       "Your prompt prefix may not be stable enough to benefit from caching.",
        "threshold_config": {"min_cache_write_tokens": 1000, "max_cache_read_ratio": 0.05},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-CA02",
        "priority": 0,
        "category": "cache",
        "title": "Cache expires between sessions",
        "description": "Sessions with high cache writes are followed by gaps longer than 1 hour, "
                       "causing cache expiry before the next session can reuse it.",
        "threshold_config": {"cache_expiry_minutes": 60, "min_cache_write_tokens": 2000},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-CA03",
        "priority": 0,
        "category": "cache",
        "title": "Large context not using prompt cache",
        "description": "Context tokens exceed 50,000 per turn but cache tokens are near zero. "
                       "Enabling prompt caching could reduce costs by up to 90% on repeated context.",
        "threshold_config": {"min_context_tokens": 50000, "max_cache_read_ratio": 0.02},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-CA04",
        "priority": 0,
        "category": "cache",
        "title": "Cache thrashing detected",
        "description": "Alternating high cache write spikes within a session suggest multiple competing "
                       "system prompts that invalidate each other's cache prefix.",
        "threshold_config": {"min_write_spikes": 3},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-CA05",
        "priority": 0,
        "category": "cache",
        "title": "Cache prefix covers less than 30% of prompt",
        "description": "Cache write tokens account for less than 30% of total input tokens. "
                       "A longer, stable prefix would cache more of your prompt and reduce repeated costs.",
        "threshold_config": {"min_cache_prefix_ratio": 0.30},
        "is_active": True,
    },
    {
        "rule_code": "DR-P0-CA06",
        "priority": 0,
        "category": "cache",
        "title": "Tool-specific cache advice for large codebase",
        "description": "You are using a tool with a large codebase context but no cache reads detected. "
                       "Consider enabling prompt caching in your tool's configuration.",
        "threshold_config": {"min_context_tokens": 30000, "tool_names": ["aider", "claude_code"]},
        "is_active": True,
    },
]

# P1–P3 stubs (is_active=false) — framework exists, detection deferred
P1_P3_STUBS = [
    # P1 stubs
    {"rule_code": "DR-P1-C01", "priority": 1, "category": "cost",
     "title": "Token waste from verbose prompts", "description": "Prompts are longer than necessary for the task complexity.", "is_active": False},
    {"rule_code": "DR-P1-C02", "priority": 1, "category": "cost",
     "title": "Model version lag", "description": "Using an older model version when a newer, cheaper version is available.", "is_active": False},
    {"rule_code": "DR-P1-S01", "priority": 1, "category": "session",
     "title": "Monday re-orientation sessions", "description": "First sessions of the week are significantly longer than mid-week.", "is_active": False},
    {"rule_code": "DR-P1-S02", "priority": 1, "category": "session",
     "title": "Knowledge loss between sessions", "description": "Repeated questions suggest context from previous sessions is not persisted.", "is_active": False},
    {"rule_code": "DR-P1-CA01", "priority": 1, "category": "cache",
     "title": "Semantic duplicate prompts", "description": "Near-identical prompts across sessions could share a cached prefix.", "is_active": False},
    # P2 stubs
    {"rule_code": "DR-P2-Q01", "priority": 2, "category": "quota",
     "title": "Team quota imbalance", "description": "One developer is consuming disproportionate team quota.", "is_active": False},
    {"rule_code": "DR-P2-S01", "priority": 2, "category": "session",
     "title": "Cross-session file context repetition", "description": "The same large file is read in every session; consider a persistent project context.", "is_active": False},
    # P3 stubs
    {"rule_code": "DR-P3-C01", "priority": 3, "category": "cost",
     "title": "Long-term spend trend anomaly", "description": "Monthly spend growth rate exceeds 30% without a corresponding increase in output.", "is_active": False},
]


def upgrade() -> None:
    op.create_table(
        "dev_recommendation_rules",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("rule_code", sa.String(20), nullable=False),
        sa.Column("priority", sa.SmallInteger, nullable=False),
        sa.Column("category", sa.String(50), nullable=False),  # cost, quota, session, cache
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("threshold_config", JSONB, nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("tier_required", sa.String(20), nullable=False, server_default="'free'"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_unique_constraint("uq_dev_rule_code", "dev_recommendation_rules", ["rule_code"])
    op.create_index("idx_dev_rules_priority", "dev_recommendation_rules", ["priority", "is_active"])

    # Seed table
    dev_rules_table = sa.table(
        "dev_recommendation_rules",
        sa.column("rule_code", sa.String),
        sa.column("priority", sa.SmallInteger),
        sa.column("category", sa.String),
        sa.column("title", sa.String),
        sa.column("description", sa.Text),
        sa.column("threshold_config", JSONB),
        sa.column("is_active", sa.Boolean),
        sa.column("tier_required", sa.String),
    )

    all_rules = []
    for rule in P0_RULES:
        all_rules.append({
            "rule_code": rule["rule_code"],
            "priority": rule["priority"],
            "category": rule["category"],
            "title": rule["title"],
            "description": rule["description"],
            "threshold_config": rule.get("threshold_config", {}),
            "is_active": rule["is_active"],
            "tier_required": "free",
        })

    for rule in P1_P3_STUBS:
        all_rules.append({
            "rule_code": rule["rule_code"],
            "priority": rule["priority"],
            "category": rule["category"],
            "title": rule["title"],
            "description": rule["description"],
            "threshold_config": {},
            "is_active": rule["is_active"],
            "tier_required": "free",
        })

    op.bulk_insert(dev_rules_table, all_rules)


def downgrade() -> None:
    op.drop_table("dev_recommendation_rules")
