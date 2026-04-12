"""seed P1 nightly rules — 57 new detection rules (priority=1)

Revision ID: dev07_dev_rule_seed_p1
Revises: dev06_dev_rule_seed_step4
Create Date: 2026-04-11

Seeds all P1 (nightly) developer recommendation rules:
  DR-MS-01..03  Model Selection          3 rules
  DR-CA-01..03  Cache Optimization       3 rules
  DR-MCP-01..03 MCP Overhead             3 rules
  DR-AG-01..05  Agent                    5 rules
  DR-CS-01..04  Config & Setup           4 rules
  DR-SW-01..04  Session Workflow         4 rules
  DR-MP-01..06  Multi-Project            6 rules
  DR-CU-01..06  Cursor                   6 rules
  DR-PO-01..02  Plan Optimization        2 stubs
  DR-CT-01..03  Cross-Tool               3 rules
  DR-PQ-01..05  Prompt Quality           5 rules (tier_required='pro', opt-in)
  DR-TA-01..06  3P Agent                 6 rules
  DR-CP-01..07  Copilot                  7 stubs (is_active=False)
  ─────────────────────────────────────────────
  Total: 57 rows, priority=1
"""

from alembic import op
import sqlalchemy as sa

revision = "dev07_dev_rule_seed_p1"
down_revision = "dev06_dev_rule_seed_step4"
branch_labels = None
depends_on = None

P1_RULES = [
    # ── Model Selection (DR-MS-01..03) ──────────────────────────────────────
    {
        "rule_code": "DR-MS-01",
        "priority": 1,
        "category": "model_selection",
        "title": "Expensive model used for simple tasks",
        "description": (
            "Opus or Sonnet was used for very lightweight tasks producing minimal output. "
            "For tasks under 100 completion tokens, Haiku delivers the same result at a "
            "fraction of the cost. Downgrade to Haiku for simple Q&A, renaming, and "
            "short code completions."
        ),
        "threshold_config": {"min_opus_simple_turns": 5, "max_output_tokens": 100},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MS-02",
        "priority": 1,
        "category": "model_selection",
        "title": "Cursor auto-mode not used — manual model selection detected",
        "description": (
            "Most Cursor requests used manually selected models rather than auto-mode. "
            "Cursor auto-mode picks the cheapest model capable of the task. Manual "
            "selection often defaults to Sonnet/Opus even when Haiku would suffice."
        ),
        "threshold_config": {"manual_pct_threshold": 80},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MS-03",
        "priority": 1,
        "category": "model_selection",
        "title": "Free tier capacity underutilized",
        "description": (
            "Many sessions were very short and used a paid model. Claude Code's free tier "
            "includes up to 200 free requests per day using Haiku. Short exploratory "
            "sessions are a perfect fit for the free tier."
        ),
        "threshold_config": {"min_sessions": 10, "max_turns": 3, "max_output_tokens": 500},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Cache Optimization (DR-CA-01..03) ────────────────────────────────────
    {
        "rule_code": "DR-CA-01",
        "priority": 1,
        "category": "cache_optimization",
        "title": "Cache busted by inactivity pauses",
        "description": (
            "The prompt cache was rebuilt multiple times this session after long pauses. "
            "Claude's cache expires after 5 minutes of inactivity, forcing a full re-read "
            "of your CLAUDE.md and context. Avoid long pauses mid-session to keep the cache warm."
        ),
        "threshold_config": {"min_busts": 3, "gap_seconds": 300, "min_cache_write_tokens": 3000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CA-02",
        "priority": 1,
        "category": "cache_optimization",
        "title": "Low cache hit rate — context not being reused",
        "description": (
            "Your cache hit rate is below 20%, meaning most prompt tokens are being "
            "re-processed from scratch each turn. Structure sessions so the stable "
            "context (CLAUDE.md, system prompt) stays at the top and doesn't change "
            "between turns — this maximises cache reuse."
        ),
        "threshold_config": {"min_hit_rate_pct": 20, "min_total_tokens": 50000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CA-03",
        "priority": 1,
        "category": "cache_optimization",
        "title": "Cache broken mid-session",
        "description": (
            "Cache reads dropped sharply mid-session — a sign that context was modified "
            "in a way that invalidated the cache. Inserting new content early in the "
            "context window forces Claude to re-process everything after it. "
            "Append new context at the end, not the beginning."
        ),
        "threshold_config": {"min_cache_tokens_before": 5000, "max_cache_tokens_after": 500},
        "is_active": True,
        "tier_required": "free",
    },
    # ── MCP Overhead (DR-MCP-01..03) ─────────────────────────────────────────
    {
        "rule_code": "DR-MCP-01",
        "priority": 1,
        "category": "mcp_overhead",
        "title": "MCP servers bloating context at startup",
        "description": (
            "Sessions started with very high input tokens — a sign that MCP server "
            "tool definitions are consuming significant startup context. Each connected "
            "MCP server adds its full tool schema to every request. Disconnect MCP servers "
            "you don't actively use in each project."
        ),
        "threshold_config": {"min_startup_tokens": 15000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MCP-02",
        "priority": 1,
        "category": "mcp_overhead",
        "title": "MCP servers connected but tools not called",
        "description": (
            "Sessions had high startup tokens (MCP overhead) but very few MCP tool calls. "
            "MCP servers that are connected but never used still inject their schemas "
            "into every request. Audit connected MCP servers and remove any you don't "
            "actively use in your current project."
        ),
        "threshold_config": {"max_tool_calls_per_session": 2, "min_startup_tokens": 10000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MCP-03",
        "priority": 1,
        "category": "mcp_overhead",
        "title": "High MCP tool call volume — consider batching",
        "description": (
            "Sessions had very high MCP tool call counts. Each MCP tool call adds a "
            "round-trip to the context. If you're calling the same MCP tool repeatedly "
            "with similar inputs, consider batching them or caching results locally "
            "to reduce per-request overhead."
        ),
        "threshold_config": {"min_tool_calls": 30},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Agent (DR-AG-01..05) ──────────────────────────────────────────────────
    {
        "rule_code": "DR-AG-01",
        "priority": 1,
        "category": "agent",
        "title": "Agent runaway loop detected",
        "description": (
            "A session exceeded 50 turns or consumed tokens at a very high rate — "
            "signs of an agent loop. Runaway agents can exhaust your API budget in "
            "minutes. Always set --max-turns when running agents, and monitor token "
            "rate for automated jobs."
        ),
        "threshold_config": {"max_turns": 50, "max_tokens_per_min": 10000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-AG-02",
        "priority": 1,
        "category": "agent",
        "title": "Subagent using expensive model for simple coordination",
        "description": (
            "Subagent sessions (short Sonnet turns, low output) are using the full "
            "Sonnet model for orchestration. Coordination and routing logic doesn't "
            "require Sonnet's capabilities — use Haiku for orchestrator turns and "
            "reserve Sonnet/Opus for the actual reasoning steps."
        ),
        "threshold_config": {"max_output_tokens": 200, "min_sessions": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-AG-03",
        "priority": 1,
        "category": "agent",
        "title": "Idle time between agent turns — teammate waiting",
        "description": (
            "Long gaps between turns in multi-turn sessions suggest a human or system "
            "is waiting on Claude's output before continuing. Idle time extends session "
            "duration, keeping context warm costs more if you're charged per session-minute. "
            "Structure agent workflows to batch follow-up instructions."
        ),
        "threshold_config": {"min_gap_minutes": 15, "min_turns": 10},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-AG-04",
        "priority": 1,
        "category": "agent",
        "title": "Agent team too large — diminishing returns",
        "description": (
            "Sessions had very high average tokens per turn, suggesting multiple agents "
            "all receiving the full shared context. In large multi-agent setups, each "
            "additional agent multiplies the context cost. Reduce team size or use "
            "role-specific context injection instead of full shared context."
        ),
        "threshold_config": {"max_avg_tokens_per_turn": 15000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-AG-05",
        "priority": 1,
        "category": "agent",
        "title": "Parallel agents without worktrees — context collision risk",
        "description": (
            "Concurrent sessions on the same project were detected. Running parallel "
            "Claude agents on the same working directory without worktrees causes file "
            "conflicts and forces each agent to re-read each other's changes. "
            "Use `claude --worktree` or git worktrees for parallel agentic work."
        ),
        "threshold_config": {"min_concurrent_sessions": 2},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Config & Setup (DR-CS-01..04) ────────────────────────────────────────
    {
        "rule_code": "DR-CS-01",
        "priority": 1,
        "category": "config_setup",
        "title": "CLAUDE.md too large — bloating every session",
        "description": (
            "Session startup tokens are very high, indicating a large CLAUDE.md file "
            "is being injected into every request. CLAUDE.md is read at the start of "
            "every session — keep it under 500 tokens. Move project-specific details "
            "to separate files loaded on demand."
        ),
        "threshold_config": {"max_startup_tokens": 6000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CS-02",
        "priority": 1,
        "category": "config_setup",
        "title": "No .claudeignore — Claude reading build artifacts",
        "description": (
            "Claude read files from common build/dependency directories (node_modules, "
            "dist, .git, vendor). These directories can contain thousands of files that "
            "Claude will index and read unnecessarily. Add a .claudeignore file to "
            "exclude them, the same way .gitignore works."
        ),
        "threshold_config": {},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CS-03",
        "priority": 1,
        "category": "config_setup",
        "title": "Stale or over-configured plugins bloating startup",
        "description": (
            "Session startup context is consistently very high across all sessions. "
            "This often indicates stale or over-configured IDE plugins injecting large "
            "system prompts. Audit your Claude Code extension settings and remove "
            "plugins you no longer actively use."
        ),
        "threshold_config": {"min_startup_tokens": 12000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CS-04",
        "priority": 1,
        "category": "config_setup",
        "title": "Large repository with no .claudeignore",
        "description": (
            "This project has many unique files being read and Claude is accessing "
            "ignored-directory paths. Large repositories without .claudeignore cause "
            "Claude to waste tokens on generated files, dependencies, and build artifacts. "
            "A well-configured .claudeignore can cut session startup costs by 30-50%."
        ),
        "threshold_config": {"min_unique_files": 50},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Session Workflow (DR-SW-01..04) ──────────────────────────────────────
    {
        "rule_code": "DR-SW-01",
        "priority": 1,
        "category": "session_workflow",
        "title": "Plan mode underused — long explore-before-code sessions",
        "description": (
            "Sessions show many file reads with little early output — the classic "
            "pattern of Claude exploring before writing. Plan mode (/plan) forces "
            "upfront scoping so Claude proposes an approach before writing any code, "
            "avoiding expensive re-reads and rewrites."
        ),
        "threshold_config": {"min_file_reads": 10, "max_output_tokens": 2000, "min_turns": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-SW-02",
        "priority": 1,
        "category": "session_workflow",
        "title": "No max-turns limit in long automation sessions",
        "description": (
            "Automated sessions ran for 25+ turns with no sign of a turn limit. "
            "Without --max-turns, there's no ceiling on how long an agent runs. "
            "Set --max-turns 20 for most automation tasks; increase only for "
            "well-tested pipelines."
        ),
        "threshold_config": {"min_turns": 25},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-SW-03",
        "priority": 1,
        "category": "session_workflow",
        "title": "Verbose output increasing context size",
        "description": (
            "Claude's output tokens are consistently much higher than input tokens. "
            "Verbose narrative responses grow the context window for subsequent turns. "
            "Instruct Claude to be concise: 'reply in bullet points', 'no explanations "
            "unless asked', or 'show only diffs, not full files'."
        ),
        "threshold_config": {"output_to_input_ratio": 2.5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-SW-04",
        "priority": 1,
        "category": "session_workflow",
        "title": "No session handoff notes — high restart context cost",
        "description": (
            "New sessions on the same project frequently start with very high input "
            "tokens, suggesting Claude is re-reading project structure from scratch. "
            "End each session by asking Claude to write a brief status note. "
            "Load it at the start of the next session to skip the re-exploration."
        ),
        "threshold_config": {"min_restart_startup_tokens": 10000, "min_prev_session_turns": 15},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Multi-Project (DR-MP-01..06) ──────────────────────────────────────────
    {
        "rule_code": "DR-MP-01",
        "priority": 1,
        "category": "multi_project",
        "title": "Context bleed across projects in same session",
        "description": (
            "A single session accessed files from multiple different projects. "
            "Context from one project pollutes Claude's understanding of another, "
            "leading to incorrect assumptions and wasted tokens correcting them. "
            "Use separate Claude sessions per repository."
        ),
        "threshold_config": {"min_distinct_projects": 2},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MP-02",
        "priority": 1,
        "category": "multi_project",
        "title": "Re-explaining architecture across sessions",
        "description": (
            "Sessions consistently start with heavy file reads but no writes in the "
            "first few turns — Claude is re-learning the architecture each time. "
            "Document architectural decisions in CLAUDE.md to avoid re-deriving them "
            "from source files in every new session."
        ),
        "threshold_config": {"min_startup_reads": 8, "max_early_writes": 0},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MP-03",
        "priority": 1,
        "category": "multi_project",
        "title": "No cross-repo CLAUDE.md for shared context",
        "description": (
            "Multiple projects share files or patterns but have no shared CLAUDE.md. "
            "If you work across repos that share a common stack, create a global "
            "CLAUDE.md at ~/.claude/CLAUDE.md with shared conventions — Claude loads "
            "it for every session across all projects."
        ),
        "threshold_config": {"min_projects": 2},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MP-04",
        "priority": 1,
        "category": "multi_project",
        "title": "Same files read multiple times in one day",
        "description": (
            "The same files were read by Claude multiple times on the same day across "
            "different sessions. Each session re-reads these files from scratch. "
            "Use /compact between sessions on the same file, or load a session summary "
            "that includes the key facts from that file."
        ),
        "threshold_config": {"min_redundant_reads": 3},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MP-05",
        "priority": 1,
        "category": "multi_project",
        "title": "No progress handoff between same-project sessions",
        "description": (
            "New sessions on the same project start with very heavy context loads "
            "shortly after a previous session ended. This means the previous session's "
            "progress isn't being passed forward. Always end sessions with a brief "
            "summary prompt so the next session can pick up cleanly."
        ),
        "threshold_config": {"max_gap_hours": 4, "min_startup_tokens": 10000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-MP-06",
        "priority": 1,
        "category": "multi_project",
        "title": "Global CLAUDE.md overused — project-specific context missing",
        "description": (
            "Startup context is uniformly high across very different projects — "
            "suggesting a large global CLAUDE.md is loaded regardless of relevance. "
            "Keep the global CLAUDE.md under 200 tokens and put project-specific "
            "context in per-project CLAUDE.md files."
        ),
        "threshold_config": {"min_startup_tokens": 8000, "min_projects": 3},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Cursor (DR-CU-01..06) ─────────────────────────────────────────────────
    {
        "rule_code": "DR-CU-01",
        "priority": 1,
        "category": "cursor",
        "title": "Cursor @Codebase overused for simple questions",
        "description": (
            "You used @Codebase for questions that produced very little output. "
            "@Codebase sends your entire indexed codebase as context. Use @filename "
            "for targeted context — 90% cheaper for specific questions."
        ),
        "threshold_config": {"min_overuse_count": 3, "max_output_tokens": 500, "min_input_tokens": 15000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CU-02",
        "priority": 1,
        "category": "cursor",
        "title": "Cursor Composer used for single-file tasks",
        "description": (
            "Composer sessions are significantly more expensive than Chat sessions. "
            "Composer carries full multi-file edit overhead even for single-file changes. "
            "Reserve Composer for multi-file edits; use Chat for questions and single-file work."
        ),
        "threshold_config": {"composer_vs_chat_ratio": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CU-03",
        "priority": 1,
        "category": "cursor",
        "title": "Cursor background agent running without timeout",
        "description": (
            "Long-running Cursor sessions with significant token consumption suggest "
            "background agents without timeouts. Background agents without timeouts "
            "can run indefinitely. Set task timeouts in Cursor settings to prevent "
            "runaway background agent costs."
        ),
        "threshold_config": {"min_duration_minutes": 30, "min_tokens": 10000},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CU-04",
        "priority": 1,
        "category": "cursor",
        "title": "Cursor MAX mode always on",
        "description": (
            "MAX/Opus mode is being used for almost all Cursor requests. MAX mode "
            "applies a 20% surcharge and uses the most expensive model. Keep it off "
            "by default — enable only when you specifically need 200+ tool calls or "
            "extended context."
        ),
        "threshold_config": {"max_mode_pct_threshold": 80},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CU-05",
        "priority": 1,
        "category": "cursor",
        "title": "Cursor Agent used for simple tasks",
        "description": (
            "Many Cursor Agent sessions used fewer than 5 tool calls — these are "
            "simple tasks that Chat mode handles at a fraction of the cost. Agent mode "
            "carries full orchestration overhead even for single-file edits."
        ),
        "threshold_config": {"max_tool_calls": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CU-06",
        "priority": 1,
        "category": "cursor",
        "title": "Cursor API billing with no spending cap",
        "description": (
            "High Cursor API spend was detected with no spending cap visible. "
            "Set a hard spending limit in Cursor Settings → Account to prevent "
            "surprise overage bills when agents run longer than expected."
        ),
        "threshold_config": {"min_spend_cents": 1000},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Plan Optimization (DR-PO-01..02) — stubs, spec TBD ───────────────────
    {
        "rule_code": "DR-PO-01",
        "priority": 1,
        "category": "plan_optimization",
        "title": "Plan mode underutilized for complex tasks",
        "description": (
            "Complex multi-file tasks were completed without using plan mode. "
            "Plan mode allows reviewing the approach before execution, avoiding "
            "costly mid-task pivots."
        ),
        "threshold_config": {},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-PO-02",
        "priority": 1,
        "category": "plan_optimization",
        "title": "Plan not followed — significant deviation from initial proposal",
        "description": (
            "Sessions showed a large gap between planned and executed steps, "
            "suggesting the plan wasn't followed or was abandoned mid-task. "
            "This leads to context bloat from the unused plan remaining in context."
        ),
        "threshold_config": {},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Cross-Tool (DR-CT-01..03) ─────────────────────────────────────────────
    {
        "rule_code": "DR-CT-01",
        "priority": 1,
        "category": "cross_tool",
        "title": "Expensive tool used for lightweight tasks",
        "description": (
            "A premium AI tool handled many very lightweight tasks that could be "
            "done for free. For simple autocomplete, renaming, and formatting tasks, "
            "Copilot Free or GitHub Copilot handles these at zero marginal cost."
        ),
        "threshold_config": {"min_lightweight_requests": 10, "min_cost_cents": 50},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CT-02",
        "priority": 1,
        "category": "cross_tool",
        "title": "Same files worked on by multiple tools in one day",
        "description": (
            "Multiple AI tools accessed the same files on the same day. Switching "
            "tools mid-task means rebuilding context from scratch in each tool. "
            "Pick one tool per file/task to avoid duplicate context costs."
        ),
        "threshold_config": {"min_shared_files": 5},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CT-03",
        "priority": 1,
        "category": "cross_tool",
        "title": "Credit burn rate projects high monthly spend",
        "description": (
            "At your current usage pace, projected monthly spend is significant. "
            "If you're on a subscription plan, check whether your API key is "
            "overriding your subscription billing."
        ),
        "threshold_config": {"min_daily_spend_cents": 70, "min_projection_cents": 2000},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Prompt Quality (DR-PQ-01..05) — opt-in, tier_required='pro' ──────────
    {
        "rule_code": "DR-PQ-01",
        "priority": 1,
        "category": "prompt_quality",
        "title": "Vague first prompts causing multi-turn clarification loops",
        "description": (
            "Multiple sessions started with very short first prompts and required "
            "5+ turns to complete. Specific, detailed prompts get it right on the "
            "first try — saving clarification loops."
        ),
        "threshold_config": {"min_vague_sessions": 5, "max_first_turn_tokens": 200, "min_turns": 5},
        "is_active": True,
        "tier_required": "pro",
    },
    {
        "rule_code": "DR-PQ-02",
        "priority": 1,
        "category": "prompt_quality",
        "title": "Repeated intent — re-explaining the same context",
        "description": (
            "Sessions show consistently heavy user input across most turns — "
            "a sign of repeated re-explaining. Be specific upfront: the first attempt "
            "with full context typically gets the best result."
        ),
        "threshold_config": {"min_repeat_sessions": 3, "heavy_input_pct": 60},
        "is_active": True,
        "tier_required": "pro",
    },
    {
        "rule_code": "DR-PQ-03",
        "priority": 1,
        "category": "prompt_quality",
        "title": "Sending context Claude already has from CLAUDE.md",
        "description": (
            "Prompts appear to contain information already in CLAUDE.md. "
            "Claude loads CLAUDE.md at the start of every session — there's no need "
            "to repeat project conventions, stack info, or team preferences in prompts."
        ),
        "threshold_config": {},
        "is_active": True,
        "tier_required": "pro",
    },
    {
        "rule_code": "DR-PQ-04",
        "priority": 1,
        "category": "prompt_quality",
        "title": "Task scope too large — single prompt writing to 4+ files",
        "description": (
            "Many first turns resulted in writes to 4+ files immediately. "
            "Single prompts requesting changes across many files keep context bloated "
            "and make it harder to review Claude's work. "
            "Break large tasks into focused per-file prompts."
        ),
        "threshold_config": {"min_broad_prompts": 3, "min_files_written": 4},
        "is_active": True,
        "tier_required": "pro",
    },
    {
        "rule_code": "DR-PQ-05",
        "priority": 1,
        "category": "prompt_quality",
        "title": "Long prompts describing code instead of using @file references",
        "description": (
            "Long first prompts were sent with no file reads — likely describing code "
            "structure in text. Use @filename references instead: Claude gets the same "
            "context from the actual file in fewer tokens."
        ),
        "threshold_config": {"min_verbose_prompts": 5, "min_prompt_tokens": 1500},
        "is_active": True,
        "tier_required": "pro",
    },
    # ── Third-Party Agent (DR-TA-01..06) ─────────────────────────────────────
    {
        "rule_code": "DR-TA-01",
        "priority": 1,
        "category": "third_party_agent",
        "title": "Third-party agent stuck in loop",
        "description": (
            "A third-party agent session had very high turn counts with low progress "
            "signals. Agent loops accumulate context rapidly and often produce "
            "diminishing returns after the loop threshold. Add loop detection and "
            "maximum iteration guards to your agent implementation."
        ),
        "threshold_config": {"max_turns": 40, "min_sessions": 2},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-TA-02",
        "priority": 1,
        "category": "third_party_agent",
        "title": "Agent context accumulating without pruning",
        "description": (
            "Third-party agent sessions show steadily growing input token counts "
            "without any compaction. Agents that append all history without pruning "
            "hit the context limit faster and cost more per turn. Implement sliding "
            "window context management in your agent framework."
        ),
        "threshold_config": {"min_context_growth_ratio": 2.0},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-TA-03",
        "priority": 1,
        "category": "third_party_agent",
        "title": "Agent using API billing despite subscription availability",
        "description": (
            "Third-party agent requests are routed through the API with direct billing "
            "while a subscription plan is available. Configure your agent to use the "
            "subscription endpoint to avoid per-token charges."
        ),
        "threshold_config": {"api_billing_pct": 90},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-TA-04",
        "priority": 1,
        "category": "third_party_agent",
        "title": "No multi-model routing in agent pipeline",
        "description": (
            "All agent requests use the same model regardless of task complexity. "
            "Agent pipelines can route simple classification and extraction steps "
            "to Haiku and reserve Sonnet/Opus for complex reasoning, reducing "
            "pipeline cost by 60-80% with minimal quality impact."
        ),
        "threshold_config": {"distinct_models_threshold": 2},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-TA-05",
        "priority": 1,
        "category": "third_party_agent",
        "title": "Agent pipeline without a cost proxy or budget guard",
        "description": (
            "Agent sessions are making direct API calls without any cost proxy "
            "or budget guard in the path. Without a cost proxy, a single runaway "
            "agent job can exhaust your monthly budget. Route agent traffic through "
            "a proxy that enforces per-job token budgets."
        ),
        "threshold_config": {"min_spend_cents": 500},
        "is_active": True,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-TA-06",
        "priority": 1,
        "category": "third_party_agent",
        "title": "Agent running unmonitored during off-hours",
        "description": (
            "High-cost agent activity was detected during off-hours with no apparent "
            "monitoring. Unmonitored off-hours agents can exhaust budgets before "
            "anyone can intervene. Set up spend alerts and automatic shutoffs for "
            "off-hours agent jobs."
        ),
        "threshold_config": {"min_off_hours_spend_cents": 300},
        "is_active": True,
        "tier_required": "free",
    },
    # ── Copilot (DR-CP-01..07) — stubs, is_active=False ─────────────────────
    {
        "rule_code": "DR-CP-01",
        "priority": 1,
        "category": "copilot",
        "title": "Copilot: Low completion acceptance rate",
        "description": (
            "GitHub Copilot completion suggestions have a low acceptance rate. "
            "Low acceptance means tokens are spent generating suggestions that get "
            "discarded. Tune Copilot's trigger settings to reduce unwanted suggestions."
        ),
        "threshold_config": {},
        "is_active": False,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CP-02",
        "priority": 1,
        "category": "copilot",
        "title": "Copilot: Premium model used for all completions",
        "description": (
            "All Copilot completions are using the premium model tier. "
            "Basic completions and line-level suggestions work fine on the "
            "standard model — reserve premium for multi-line and complex suggestions."
        ),
        "threshold_config": {},
        "is_active": False,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CP-03",
        "priority": 1,
        "category": "copilot",
        "title": "Copilot: Chat used for file-level refactors",
        "description": (
            "Copilot Chat sessions are performing file-level refactors that would "
            "be better handled by Copilot Edits or Workspace mode for multi-file context."
        ),
        "threshold_config": {},
        "is_active": False,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CP-04",
        "priority": 1,
        "category": "copilot",
        "title": "Copilot: Workspace context overused",
        "description": (
            "Copilot Workspace context is being used for simple single-file questions. "
            "Workspace context includes the full repo index — expensive for questions "
            "that only need the current file."
        ),
        "threshold_config": {},
        "is_active": False,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CP-05",
        "priority": 1,
        "category": "copilot",
        "title": "Copilot: No seat license — using API billing",
        "description": (
            "Copilot usage is billed per-API-call rather than via a seat license. "
            "For regular daily use, a Copilot Business seat ($19/month) is more "
            "cost-effective than API billing above a low usage threshold."
        ),
        "threshold_config": {},
        "is_active": False,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CP-06",
        "priority": 1,
        "category": "copilot",
        "title": "Copilot: Duplicate with Claude Code usage",
        "description": (
            "Both Copilot and Claude Code are being used heavily on the same project. "
            "Context switching between tools rebuilds context in each. Choose the "
            "primary tool for each project and use the other only as a fallback."
        ),
        "threshold_config": {},
        "is_active": False,
        "tier_required": "free",
    },
    {
        "rule_code": "DR-CP-07",
        "priority": 1,
        "category": "copilot",
        "title": "Copilot: Agent mode without guardrails",
        "description": (
            "Copilot agent sessions ran without apparent turn limits or spend caps. "
            "Configure Copilot agent max-steps and set a monthly spend limit in "
            "GitHub Copilot settings."
        ),
        "threshold_config": {},
        "is_active": False,
        "tier_required": "free",
    },
]


def upgrade() -> None:
    import json

    conn = op.get_bind()
    for rule in P1_RULES:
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
    rule_codes = [r["rule_code"] for r in P1_RULES]
    placeholders = ", ".join(f":code_{i}" for i in range(len(rule_codes)))
    params = {f"code_{i}": code for i, code in enumerate(rule_codes)}
    conn.execute(
        sa.text(f"DELETE FROM dev_recommendation_rules WHERE rule_code IN ({placeholders})"),
        params,
    )
