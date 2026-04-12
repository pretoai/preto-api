"""seed P2 weekly and P3 monthly rules — 24 new detection rules

Revision ID: dev08_dev_rule_seed_p2_p3
Revises: dev07_dev_rule_seed_p1
Create Date: 2026-04-11

Seeds all P2 (weekly) and P3 (monthly) developer recommendation rules:
  P2 (priority=2, 14-day lookback):
    DR-CR-01..04  Code Review             4 rules
    DR-KM-01..04  Knowledge Management    4 rules
    DR-SP-01..02  Session Persistence     2 rules
    DR-IV-01..02  Image/Vision            2 rules
    DR-CD-01..03  CI/CD                   3 rules
    DR-LM-01..02  Local Model             2 rules
  P3 (priority=3, 30-day lookback):
    DR-BP-01..07  Behavioral Patterns     7 rules
  ──────────────────────────────────────────────
  Total: 24 rows (17 P2 + 7 P3)
"""

from alembic import op
import sqlalchemy as sa

revision = "dev08_dev_rule_seed_p2_p3"
down_revision = "dev07_dev_rule_seed_p1"
branch_labels = None
depends_on = None

P2_RULES = [
    # ── Code Review (DR-CR-01..04) ────────────────────────────────────────────
    {
        "rule_code": "DR-CR-01",
        "priority": 2,
        "category": "code_review",
        "title": "Whole-codebase review — scope to changed files only",
        "description": (
            "Sessions read 20+ files with very little output — a whole-codebase "
            "code review pattern. Full-codebase review loads thousands of tokens "
            "Claude won't act on. Review only changed files per PR by scoping "
            "with @filename or git diff output."
        ),
        "threshold_config": {"min_files_read": 20, "input_output_ratio": 10, "max_output_tokens": 5000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CR-02",
        "priority": 2,
        "category": "code_review",
        "title": "Code review running on every push",
        "description": (
            "Automated review-style sessions ran on many separate days this period. "
            "Running full code review on every push burns credits fast. Configure "
            "Claude to review only PRs with 50+ changed lines, or batch nightly "
            "instead of per-push."
        ),
        "threshold_config": {"min_high_review_days": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CR-03",
        "priority": 2,
        "category": "code_review",
        "title": "No review conventions in CLAUDE.md",
        "description": (
            "Review sessions had very low startup tokens — no CLAUDE.md was loaded. "
            "Without review conventions defined in CLAUDE.md, Claude re-derives your "
            "standards each session, increasing token use and inconsistency. "
            "Add a `## Code Review` section to CLAUDE.md."
        ),
        "threshold_config": {"max_startup_tokens": 500, "min_sessions": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CR-04",
        "priority": 2,
        "category": "code_review",
        "title": "Automated review sessions without token budget",
        "description": (
            "Automated review sessions ran to high cost with no apparent token limit. "
            "Without a per-session token budget, automated review jobs can spiral. "
            "Add `--max-turns` and `--output-limit` safeguards when running Claude "
            "in CI/CD pipelines."
        ),
        "threshold_config": {"min_cost_cents": 500},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Knowledge Management (DR-KM-01..04) ──────────────────────────────────
    {
        "rule_code": "DR-KM-01",
        "priority": 2,
        "category": "knowledge_management",
        "title": "Knowledge loss — same files re-read across many sessions",
        "description": (
            "The same files are being read at the start of many different sessions. "
            "This is a knowledge loss signal: what Claude learned about these files "
            "isn't being persisted. Document key decisions and architecture in CLAUDE.md "
            "to avoid re-explaining them every session."
        ),
        "threshold_config": {"min_sessions_reading": 4, "early_turns": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-KM-02",
        "priority": 2,
        "category": "knowledge_management",
        "title": "Deep path reads at session start — missing subdirectory CLAUDE.md",
        "description": (
            "Sessions start by reading deeply nested files across many subdirectories. "
            "Deep early reads suggest Claude is re-discovering subdirectory structure "
            "each session. Add CLAUDE.md files in key subdirectories to provide "
            "local context without re-reading every file."
        ),
        "threshold_config": {"min_path_depth": 4, "min_sessions": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-KM-03",
        "priority": 2,
        "category": "knowledge_management",
        "title": "No decision logging — key decisions lost between sessions",
        "description": (
            "Long, expensive sessions produced no documentation or decision records. "
            "Key decisions made with Claude are lost between sessions. End each "
            "significant session by asking Claude to summarize decisions into "
            "CLAUDE.md or an ADR — this context pays forward to every future session."
        ),
        "threshold_config": {"min_turns": 10, "min_cost_cents": 50},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-KM-04",
        "priority": 2,
        "category": "knowledge_management",
        "title": "Monorepo without package-level CLAUDE.md files",
        "description": (
            "Sessions read files across 3+ top-level directories — a strong monorepo "
            "signal. Without package-level CLAUDE.md files, Claude reloads the entire "
            "project context for each package. Add CLAUDE.md files in each package "
            "root describing its responsibilities and boundaries."
        ),
        "threshold_config": {"min_top_dirs": 3, "min_sessions": 5},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Session Persistence (DR-SP-01..02) ────────────────────────────────────
    {
        "rule_code": "DR-SP-01",
        "priority": 2,
        "category": "session_persistence",
        "title": "Failed experiment context — direction reversals in long sessions",
        "description": (
            "Long sessions had repeated direction reversals — output tokens spiked "
            "then crashed multiple times. This pattern indicates failed experiments "
            "where context accumulates but progress doesn't. Start a fresh session "
            "when an approach isn't working."
        ),
        "threshold_config": {"min_turns": 15, "min_direction_changes": 3, "drop_pct": 50},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-SP-02",
        "priority": 2,
        "category": "session_persistence",
        "title": "Domain switching mid-session",
        "description": (
            "Sessions spanned multiple different projects — switching domains mid-session. "
            "Each domain switch forces Claude to carry irrelevant context from the "
            "previous project. Use separate Claude sessions for separate repositories "
            "or domains."
        ),
        "threshold_config": {"min_distinct_projects": 2, "min_sessions": 3},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Image/Vision (DR-IV-01..02) ───────────────────────────────────────────
    {
        "rule_code": "DR-IV-01",
        "priority": 2,
        "category": "image_vision",
        "title": "Screenshots of text — paste as plain text instead",
        "description": (
            "Requests used images where text context was minimal — likely screenshots "
            "of error messages or log output. Images of text are 3-5x more expensive "
            "than pasting the text directly. Copy error messages and stack traces "
            "as plain text instead of screenshots."
        ),
        "threshold_config": {"min_image_tokens": 500, "min_requests": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-IV-02",
        "priority": 2,
        "category": "image_vision",
        "title": "Uncropped full-screen screenshots",
        "description": (
            "Very large image token counts suggest full-screen screenshots. "
            "Claude only needs the relevant UI region — a 400×300 crop costs "
            "roughly 4x less than a 1920×1080 full-screen. "
            "Crop screenshots to just the area you're asking about."
        ),
        "threshold_config": {"min_image_tokens": 2000},
        "is_active": True,
        "tier_required": "free",
    },
    # ── CI/CD (DR-CD-01..03) ──────────────────────────────────────────────────
    {
        "rule_code": "DR-CD-01",
        "priority": 2,
        "category": "cicd",
        "title": "Headless mode not used in CI — verbose prose output",
        "description": (
            "Automated off-hours sessions produced verbose prose output. In CI/CD "
            "pipelines, use `--output-format stream-json` or headless mode to suppress "
            "formatted prose output — you only need tool results, not narrative."
        ),
        "threshold_config": {"min_output_tokens": 5000, "min_tool_calls": 10},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CD-02",
        "priority": 2,
        "category": "cicd",
        "title": "Automated sessions without --max-turns safeguard",
        "description": (
            "High-cost automated sessions ran 20+ turns each without a turn limit. "
            "Without `--max-turns`, automated Claude sessions have no ceiling. "
            "Add `--max-turns 15` and `--disallowedTools Edit` safeguards to "
            "prevent runaway CI costs."
        ),
        "threshold_config": {"min_cost_cents": 200, "min_turns": 20},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CD-03",
        "priority": 2,
        "category": "cicd",
        "title": "Interactive mode detected in CI pipeline",
        "description": (
            "Automated sessions had long average gaps between turns — a sign of "
            "interactive prompting in CI. Interactive sessions in CI pipelines waste "
            "runner minutes waiting. Use `claude --print` (non-interactive) for CI "
            "jobs to process all turns without human pause."
        ),
        "threshold_config": {"min_turn_gap_seconds": 120, "min_sessions": 2},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Local Model (DR-LM-01..02) ────────────────────────────────────────────
    {
        "rule_code": "DR-LM-01",
        "priority": 2,
        "category": "local_model",
        "title": "Paid API used for trivial single-turn tasks",
        "description": (
            "Many single-turn requests used fewer than 1,000 tokens each — simple "
            "enough for a local model. Tasks like autocomplete, short Q&A, and simple "
            "transforms run well on Ollama/Qwen at zero API cost. Route simple tasks "
            "locally, reserve the API for complex agentic work."
        ),
        "threshold_config": {"min_trivial_requests": 20, "max_total_tokens": 1000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-LM-02",
        "priority": 2,
        "category": "local_model",
        "title": "Gemini Flash free tier not used",
        "description": (
            "Significant API spend was detected with no Gemini Flash usage. "
            "Gemini 1.5 Flash has a generous free tier (15 RPM, 1M tokens/day) and "
            "is competitive for summarization, simple edits, and explanation tasks. "
            "Mixing in Gemini Flash for lower-stakes work can cut costs significantly."
        ),
        "threshold_config": {"min_spend_cents": 1000},
        "is_active": True,
        "tier_required": "free",
    },
]

P3_RULES = [
    # ── Behavioral Patterns (DR-BP-01..07) ───────────────────────────────────
    {
        "rule_code": "DR-BP-01",
        "priority": 3,
        "category": "behavioral_pattern",
        "title": "End-of-day burnout pattern — afternoon sessions more expensive",
        "description": (
            "Afternoon sessions are significantly more expensive than morning sessions. "
            "Fatigue leads to vaguer prompts, more retries, and longer context chains. "
            "Schedule complex agentic work in the morning and save reviews for afternoon."
        ),
        "threshold_config": {"afternoon_worse_pct": 25, "min_sessions_per_bucket": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BP-02",
        "priority": 3,
        "category": "behavioral_pattern",
        "title": "Monday reorientation — high startup cost to restart the week",
        "description": (
            "Monday sessions average significantly higher startup tokens than other "
            "weekdays — a weekly context re-establishment pattern. Keep a session-end "
            "summary doc and load it at Monday's first session to skip the reorientation."
        ),
        "threshold_config": {"monday_worse_pct": 40},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BP-03",
        "priority": 3,
        "category": "behavioral_pattern",
        "title": "Context reset after meetings",
        "description": (
            "Sessions starting 25–90 minutes after a previous session had very high "
            "startup tokens — a post-meeting context reset pattern. Before meetings, "
            "ask Claude to write a brief status snapshot. Load it when you resume "
            "to skip the re-explanation."
        ),
        "threshold_config": {"min_gap_minutes": 25, "max_gap_minutes": 90, "min_startup_tokens": 8000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BP-04",
        "priority": 3,
        "category": "behavioral_pattern",
        "title": "Expensive model used during off-peak hours",
        "description": (
            "Opus requests are running during off-peak hours (night/early morning). "
            "Late-night or early-morning work tends to be lower-stakes. Switch to "
            "Sonnet or Haiku for off-peak work; save Opus for peak-hour complex "
            "reasoning sessions."
        ),
        "threshold_config": {"min_offpeak_requests": 10},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BP-05",
        "priority": 3,
        "category": "behavioral_pattern",
        "title": "Weekend sessions significantly more expensive than weekdays",
        "description": (
            "Weekend sessions cost significantly more than weekday sessions. "
            "Weekend work without teammates to review often leads to longer, more "
            "exploratory sessions. Consider batching weekend work into shorter, "
            "more focused sessions with explicit goals."
        ),
        "threshold_config": {"min_cost_ratio": 1.5, "min_weekend_sessions": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BP-06",
        "priority": 3,
        "category": "behavioral_pattern",
        "title": "Session duration sweet spot identified",
        "description": (
            "Analysis of your sessions shows a clear optimal duration range for "
            "cost-per-output efficiency. Longer sessions beyond this range show "
            "diminishing returns as context accumulates. Target the optimal duration "
            "with clear exit criteria for each session."
        ),
        "threshold_config": {"min_sessions_per_bucket": 3, "bucket_width_minutes": 10},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-BP-07",
        "priority": 3,
        "category": "behavioral_pattern",
        "title": "Prompt length correlated with session efficiency",
        "description": (
            "Analysis of your sessions shows a clear correlation between first-prompt "
            "length and output quality. Sessions started with the optimal prompt length "
            "produce significantly more output per turn than others."
        ),
        "threshold_config": {"min_sessions_per_bucket": 5},
        "is_active": True,
        "tier_required": "free",
    },
]

ALL_RULES = P2_RULES + P3_RULES


def upgrade() -> None:
    import json

    conn = op.get_bind()
    for rule in ALL_RULES:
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
                "threshold_config": json.dumps(rule["threshold_config"]),
                "is_active": rule["is_active"],
                "tier_required": rule["tier_required"],
            },
        )


def downgrade() -> None:
    conn = op.get_bind()
    rule_codes = [r["rule_code"] for r in ALL_RULES]
    placeholders = ", ".join(f":code_{i}" for i in range(len(rule_codes)))
    params = {f"code_{i}": code for i, code in enumerate(rule_codes)}
    conn.execute(
        sa.text(f"DELETE FROM dev_recommendation_rules WHERE rule_code IN ({placeholders})"),
        params,
    )
