"""seed Step 4 P0 rules — 29 new detection rules

Revision ID: dev06_dev_rule_seed_step4
Revises: dev05_developer_projects
Create Date: 2026-04-11

Inserts the 29 P0 rules defined in Step 4: Rule Engine spec.
Categories: context_management (7), file_analysis (6), peak_timing (8),
billing_account (8). All seeded is_active=True, priority=0, tier_required='free'.

These rules complement (not replace) the existing DR-P0-* rules from dev02.
"""

from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
import sqlalchemy as sa

revision = "dev06_dev_rule_seed_step4"
down_revision = "dev05_developer_projects"
branch_labels = None
depends_on = None

# ---------------------------------------------------------------------------
# Step 4 rule definitions
# ---------------------------------------------------------------------------

STEP4_RULES = [
    # ── Context Management (7 rules: DR-CM-01 … DR-CM-07) ───────────────────
    {
        "rule_code": "DR-CM-01",
        "priority": 0,
        "category": "context_management",
        "title": "Context window bloat detected",
        "description": (
            "Your context window hit a high utilisation percentage in this session. "
            "Quality degrades after 80% usage — Claude starts forgetting earlier "
            "instructions. Use /compact after each subtask to keep context lean."
        ),
        "threshold_config": {"peak_pct_threshold": 80},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CM-02",
        "priority": 0,
        "category": "context_management",
        "title": "Session too long — context decay likely",
        "description": (
            "This session exceeded 20 turns or triggered 2+ auto-compactions. "
            "Long sessions accumulate stale context — each message costs more tokens "
            "because Claude re-processes the full history. Break work into focused sessions."
        ),
        "threshold_config": {"max_turns": 20, "max_compactions": 2},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CM-03",
        "priority": 0,
        "category": "context_management",
        "title": "Long session without /compact",
        "description": (
            "This session had 15+ turns and high context usage but no /compact was used. "
            "Running /compact at natural breakpoints keeps context lean and output quality high. "
            "After each completed subtask, run /compact."
        ),
        "threshold_config": {"min_turns": 15, "context_pct_threshold": 60},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CM-04",
        "priority": 0,
        "category": "context_management",
        "title": "Multi-task session detected",
        "description": (
            "This session touched files in 3+ distinct areas of your codebase — likely "
            "multiple unrelated tasks in one session. Each task's context becomes dead weight "
            "for the next. Use /clear between unrelated tasks."
        ),
        "threshold_config": {"min_distinct_dirs": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CM-05",
        "priority": 0,
        "category": "context_management",
        "title": "Large tool output added to context",
        "description": (
            "A tool call added 5K+ tokens to your context in a single turn. "
            "Large tool outputs (test runs, grep results, file reads) stay in context for the "
            "rest of the session. Scope commands tightly and use hooks to truncate output."
        ),
        "threshold_config": {"token_delta_threshold": 5000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CM-06",
        "priority": 0,
        "category": "context_management",
        "title": "Subagent underuse — exploration pollutes context",
        "description": (
            "10+ unique files were read in this session with heavy exploration in the first "
            "5 turns. Heavy codebase exploration pollutes your main context window. "
            "Use subagents for investigation: 'Use subagents to investigate how auth works'."
        ),
        "threshold_config": {"min_unique_files": 10, "min_early_reads": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CM-07",
        "priority": 0,
        "category": "context_management",
        "title": "Auto-compaction triggered repeatedly this week",
        "description": (
            "Auto-compaction fired in 3+ sessions this week. Auto-compaction fires at "
            "~83% context capacity — by then you've been operating with degraded context. "
            "Run /compact proactively at natural breakpoints before 70%."
        ),
        "threshold_config": {"min_sessions_with_compaction": 3},
        "is_active": True,
        "tier_required": "free",
    },

    # ── File & Codebase Analysis (6 rules: DR-FA-01 … DR-FA-06) ─────────────
    {
        "rule_code": "DR-FA-01",
        "priority": 0,
        "category": "file_analysis",
        "title": "Redundant file re-reads in session",
        "description": (
            "One or more files were read 3+ times in this session. "
            "40-60% of Read tokens go to redundant reads. Once Claude has read a file, "
            "re-reading it adds full content to context again without new information."
        ),
        "threshold_config": {"min_read_count": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-FA-02",
        "priority": 0,
        "category": "file_analysis",
        "title": "Full file read for a small change",
        "description": (
            "This session consumed 10x more input tokens than output — lots of reading, "
            "very little writing. You likely read several large files to make a small change. "
            "Use line references: '@auth.ts:67-72' instead of reading the full file."
        ),
        "threshold_config": {"input_output_ratio": 10, "max_output_tokens": 2000, "min_files": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-FA-03",
        "priority": 0,
        "category": "file_analysis",
        "title": "Full codebase scan for a targeted task",
        "description": (
            "Claude read 10+ files but only modified 3 or fewer. Scanning many files for "
            "a targeted change wastes context on irrelevant code. Scope with file references "
            "or use subagents for exploration before implementation."
        ),
        "threshold_config": {"min_files_read": 10, "max_files_modified": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-FA-04",
        "priority": 0,
        "category": "file_analysis",
        "title": "Unscoped investigation — the infinite investigation anti-pattern",
        "description": (
            "15+ file read events with heavy reading in the first 5 turns. Asking Claude to "
            "'investigate' without scoping causes it to read dozens of files, filling context "
            "before any work begins. Scope narrowly or use subagents."
        ),
        "threshold_config": {"min_file_events": 15, "min_early_read_turns": 4},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-FA-05",
        "priority": 0,
        "category": "file_analysis",
        "title": "Large log or command output added to context",
        "description": (
            "A command or file read added 10K+ tokens in a single turn — "
            "that's a significant portion of your context window. Common causes: full test "
            "suites, codebase-wide grep, reading very large files. Use hooks to truncate output."
        ),
        "threshold_config": {"token_jump_threshold": 10000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-FA-06",
        "priority": 0,
        "category": "file_analysis",
        "title": "Documentation overhead inflating startup context",
        "description": (
            "Sessions start with 8K+ tokens of overhead before you type anything — "
            "likely from a large CLAUDE.md, MCP tool definitions, or custom skills. "
            "Keep CLAUDE.md under 5K tokens and disable unused MCP servers."
        ),
        "threshold_config": {"min_first_turn_tokens": 8000, "startup_ratio": 3.0},
        "is_active": True,
        "tier_required": "free",
    },

    # ── Peak Hours & Timing (8 rules: DR-PT-01 … DR-PT-08) ──────────────────
    {
        "rule_code": "DR-PT-01",
        "priority": 0,
        "category": "peak_timing",
        "title": "Heavy usage during peak hours",
        "description": (
            "60%+ of your credits this week were consumed during Anthropic's peak hours "
            "(8am–2pm ET weekdays). During peak hours, session limits are consumed "
            "35-40% faster. Shift heavy work to after 2pm ET or weekends."
        ),
        "threshold_config": {"peak_usage_pct_threshold": 60, "peak_utc_start": 12, "peak_utc_end": 18},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PT-02",
        "priority": 0,
        "category": "peak_timing",
        "title": "Consistently working during peak hours",
        "description": (
            "70%+ of your weekday usage happens during peak hours over the last 2 weeks. "
            "Off-peak hours have less throttling and better cache performance. "
            "Shifting even 2-3 heavy sessions per week to off-peak saves 20-30% of credits."
        ),
        "threshold_config": {"peak_ratio_threshold": 0.7},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PT-03",
        "priority": 0,
        "category": "peak_timing",
        "title": "Session resumed during peak — caused cache rebuild",
        "description": (
            "This session started with a full cache rebuild during peak hours. "
            "Session resumption during peak often triggers expensive cache rebuilds "
            "(1.25x rate) instead of cheap cache reads (0.1x rate). "
            "Start fresh sessions with handoff notes during peak hours."
        ),
        "threshold_config": {"min_cache_writes": 5000, "max_cache_reads": 1000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PT-04",
        "priority": 0,
        "category": "peak_timing",
        "title": "Team peak-hour collision detected",
        "description": (
            "3+ developers from your team were active simultaneously this week. "
            "Org-level rate limits are shared across your team — when everyone codes "
            "at the same time, you all hit throttling sooner. Stagger heavy sessions."
        ),
        "threshold_config": {"min_active_devs": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PT-05",
        "priority": 0,
        "category": "peak_timing",
        "title": "Weekend sessions are more efficient",
        "description": (
            "Your weekend sessions use 25%+ fewer tokens or have a higher cache hit rate "
            "than weekday sessions. This is likely due to less peak-hour throttling and "
            "better cache performance. Consider batching heavy work for weekends."
        ),
        "threshold_config": {"efficiency_diff_pct": 25},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PT-06",
        "priority": 0,
        "category": "peak_timing",
        "title": "Cache hit rate drops significantly during peak hours",
        "description": (
            "Your cache hit rate is 20%+ lower during peak hours vs off-peak. "
            "During high platform demand, cache eviction is more aggressive. "
            "Use /compact before stepping away and keep sessions active during peak."
        ),
        "threshold_config": {"cache_rate_drop_pct": 20},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PT-07",
        "priority": 0,
        "category": "peak_timing",
        "title": "Quota exhausted before reset — timing optimization possible",
        "description": (
            "You've exhausted your session quota 3+ times this week, consistently "
            "2+ hours before reset. Planning your heaviest work right after your "
            "plan's reset time gives you maximum capacity."
        ),
        "threshold_config": {"exhaustion_count": 3, "hours_before_reset": 2},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PT-08",
        "priority": 0,
        "category": "peak_timing",
        "title": "Claude quota shared between Claude Code and Claude.ai",
        "description": (
            "Both Claude Code (daemon) and Claude.ai chat usage were detected on 3+ days "
            "this week. Your subscription quota is shared — heavy chatting on Claude.ai "
            "eats into your Claude Code credits. Use free alternatives for non-coding tasks."
        ),
        "threshold_config": {"min_days_shared": 3},
        "is_active": True,
        "tier_required": "free",
    },

    # ── Multi-Account & Billing (8 rules: DR-BA-01 … DR-BA-08) ──────────────
    {
        "rule_code": "DR-BA-01",
        "priority": 0,
        "category": "billing_account",
        "title": "API key may be overriding your subscription",
        "description": (
            "You declared a subscription plan but recent sessions show API key billing. "
            "ANTHROPIC_API_KEY in your environment overrides your subscription — "
            "you may be paying API rates on top of your monthly subscription."
        ),
        "threshold_config": {"declared_plans": ["pro", "max5", "max20"], "api_billing_event_pct": 80},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BA-02",
        "priority": 0,
        "category": "billing_account",
        "title": "Stale API key — all sessions billing at API rates",
        "description": (
            "95%+ of your sessions this week used API key billing despite your declared "
            "subscription plan. A hardcoded ANTHROPIC_API_KEY in your shell config is "
            "likely causing this. Remove it: edit ~/.zshrc and delete the export line."
        ),
        "threshold_config": {"api_billing_pct": 95},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BA-03",
        "priority": 0,
        "category": "billing_account",
        "title": "Multiple API keys used across projects",
        "description": (
            "Different API keys were detected across your projects this week. "
            "This may mean you're using your personal key for work projects (charged to "
            "your personal account) or vice versa. Use direnv to auto-switch keys per directory."
        ),
        "threshold_config": {"distinct_projects": 2},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BA-04",
        "priority": 0,
        "category": "billing_account",
        "title": "Work subscription used on solo projects in team workspace",
        "description": (
            "Projects where you're the sole developer consumed a significant share of "
            "your team workspace's quota. In a team workspace, usage counts against the "
            "org's shared quota. Use a personal API key for non-work projects."
        ),
        "threshold_config": {"solo_token_pct_threshold": 30},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BA-05",
        "priority": 0,
        "category": "billing_account",
        "title": "Auto-reload may be active — frequent credit additions detected",
        "description": (
            "Usage patterns suggest your API account auto-reloaded credits 3+ times this "
            "month. Auto-reload automatically adds credits when your balance runs low — "
            "you may not realize it is happening. Check Console → Billing settings."
        ),
        "threshold_config": {"monthly_reloads": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BA-06",
        "priority": 0,
        "category": "billing_account",
        "title": "Project .env file overriding subscription",
        "description": (
            "One specific project always bills to your API key while others use your "
            "subscription. This project likely has ANTHROPIC_API_KEY set in a local .env "
            "file. Remove it and Claude Code will use your subscription instead."
        ),
        "threshold_config": {"this_project_api_pct": 90, "others_api_pct_max": 10},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BA-07",
        "priority": 0,
        "category": "billing_account",
        "title": "Team API key has no spend limit",
        "description": (
            "Your workspace has API keys without spend limits configured. "
            "Without limits, one runaway agent or automation could consume your entire "
            "org's monthly budget. Set workspace spend limits in Console → Workspace settings."
        ),
        "threshold_config": {},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BA-08",
        "priority": 0,
        "category": "billing_account",
        "title": "Multiple billing surfaces active simultaneously",
        "description": (
            "Both Claude Code (API-billed daemon) and production proxy usage were detected "
            "on the same days this week. These are billed separately — ensure you're aware "
            "of both charge streams. Your subscription covers Claude Code; proxy charges are "
            "separate API costs."
        ),
        "threshold_config": {"min_overlap_days": 3},
        "is_active": True,
        "tier_required": "free",
    },
]


def upgrade() -> None:
    conn = op.get_bind()
    # Build INSERT with ON CONFLICT DO NOTHING to be idempotent
    for rule in STEP4_RULES:
        conn.execute(
            sa.text(
                """
                INSERT INTO dev_recommendation_rules
                    (rule_code, priority, category, title, description,
                     threshold_config, is_active, tier_required)
                VALUES
                    (:rule_code, :priority, :category, :title, :description,
                     CAST(:threshold_config AS jsonb), :is_active, :tier_required)
                ON CONFLICT (rule_code) DO NOTHING
                """
            ),
            {
                "rule_code": rule["rule_code"],
                "priority": rule["priority"],
                "category": rule["category"],
                "title": rule["title"],
                "description": rule["description"],
                "threshold_config": __import__("json").dumps(rule["threshold_config"]),
                "is_active": rule["is_active"],
                "tier_required": rule["tier_required"],
            },
        )


def downgrade() -> None:
    conn = op.get_bind()
    rule_codes = [r["rule_code"] for r in STEP4_RULES]
    placeholders = ", ".join(f":code_{i}" for i in range(len(rule_codes)))
    params = {f"code_{i}": code for i, code in enumerate(rule_codes)}
    conn.execute(
        sa.text(f"DELETE FROM dev_recommendation_rules WHERE rule_code IN ({placeholders})"),
        params,
    )
