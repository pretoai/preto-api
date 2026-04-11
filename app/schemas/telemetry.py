"""Pydantic schemas for daemon telemetry ingestion endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Individual telemetry event (one LLM turn from the daemon)
# ---------------------------------------------------------------------------

class ToolCallDetail(BaseModel):
    """A single tool call within an assistant turn."""

    model_config = ConfigDict(strict=False)

    tool_name: str = Field("", description="Tool name, e.g. 'Read', 'Write', 'Bash'")
    file_path: str | None = Field(None, description="File path if tool is file-related")
    command: str | None = Field(None, description="Shell command if tool is Bash")


class TelemetryEvent(BaseModel):
    """One LLM request turn, parsed from a local log file by the preto daemon.

    Sent as part of a TelemetryBatch. The ingest endpoint ignores daemon-reported
    costs — cost_usd is always recalculated server-side from the pricing registry.
    """

    model_config = ConfigDict(strict=False)

    # Identity
    event_id: str = Field(..., description="Daemon-generated UUID for deduplication")
    session_id: str = Field("", description="Tool's native session UUID")

    # Source (always 'daemon' from the CLI)
    source: Literal["daemon"] = "daemon"

    # Timing
    timestamp: datetime = Field(..., description="ISO 8601 timestamp of the request")

    # Model
    model: str = Field("", description="Model name, e.g. 'claude-sonnet-4-6'")
    provider: str = Field("", description="Provider, e.g. 'anthropic', 'openai'")

    # Token counts — required for server-side cost calculation
    input_tokens: int = Field(0, ge=0)
    output_tokens: int = Field(0, ge=0)
    cache_read_tokens: int = Field(0, ge=0, description="Tokens read from prompt cache")
    cache_write_tokens: int = Field(0, ge=0, description="Tokens written to prompt cache")

    # Context window
    context_tokens_at_turn: int = Field(0, ge=0, description="Cumulative context size at this turn")
    context_window_pct: float = Field(0.0, ge=0.0, le=100.0, description="% of context window used at this turn")

    # Session position
    turn_number: int = Field(0, ge=0, description="1-based turn number within the session")

    # Tool calls extracted from this turn
    tool_calls: list[ToolCallDetail] = Field(default_factory=list)
    tool_calls_count: int = Field(0, ge=0, description="Number of tool_use blocks in this turn")
    files_read: list[str] = Field(default_factory=list, description="Relative paths of files read")
    files_written: list[str] = Field(default_factory=list, description="Relative paths of files written")
    commands_run: list[str] = Field(default_factory=list, description="Shell commands executed")

    # Billing context
    plan_type: str = Field("", description="e.g. 'max5', 'pro', 'api'")
    billing_mode: str = Field("", description="e.g. 'subscription', 'api_key'")

    # Optional compaction event (Claude Code /compact)
    is_compaction: bool = Field(False, description="True if this is a context compaction event")
    pre_compaction_tokens: int = Field(0, ge=0, description="Context size before compaction")

    # Optional prompt content (only when privacy_send_prompts=true)
    prompt_content: str | None = Field(None, description="User prompt text (opt-in only)")
    completion_content: str | None = Field(None, description="Assistant response text (opt-in only)")

    # Project context
    project_path_hash: str = Field("", description="SHA-256 of the project directory path")
    project_hash: str = Field("", description="SHA-256 of the project directory path (spec alias)")
    git_branch: str = Field("", description="Current git branch")


# ---------------------------------------------------------------------------
# Session summary (sent when a coding session ends)
# ---------------------------------------------------------------------------

class SessionSummary(BaseModel):
    """Aggregated summary for a completed coding session.

    The daemon computes this when a session ends (e.g. Claude Code is closed or
    idle for 30+ minutes) and includes it in the next batch upload.
    """

    model_config = ConfigDict(strict=False)

    session_id: str
    tool_name: str
    started_at: datetime
    ended_at: datetime
    duration_seconds: int = 0

    total_turns: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_cache_write_tokens: int = 0

    cache_hit_rate: float = Field(0.0, ge=0.0, le=1.0)
    peak_context_pct: float = Field(0.0, ge=0.0, le=100.0)
    compaction_count: int = 0

    unique_files_read: list[str] = Field(default_factory=list)
    duplicate_file_reads: int = 0

    models_used: list[str] = Field(default_factory=list)
    model_switches: int = 0

    project_hash: str = ""
    project_name: str = ""
    git_branch: str = ""


# ---------------------------------------------------------------------------
# Batch wrapper
# ---------------------------------------------------------------------------

class TelemetryBatch(BaseModel):
    """Top-level payload for POST /api/v1/telemetry/ingest."""

    model_config = ConfigDict(strict=False)

    daemon_version: str = Field(..., description="preto CLI version, e.g. '0.1.0'")
    tool_name: str = Field(..., description="AI coding tool, e.g. 'claude_code'")
    events: list[TelemetryEvent] = Field(..., min_length=1, max_length=100)

    # Typed completed-session summaries (sent when a session ends)
    session_summaries: list[SessionSummary] = Field(
        default_factory=list,
        description="Aggregated per-session metadata for completed sessions",
    )


# ---------------------------------------------------------------------------
# Ingest response
# ---------------------------------------------------------------------------

class IngestResponse(BaseModel):
    """Response for POST /api/v1/telemetry/ingest."""

    accepted: int
    rejected: int
    accepted_summaries: int = 0
    errors: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------

class HeartbeatRequest(BaseModel):
    """Payload for POST /api/v1/telemetry/heartbeat."""

    model_config = ConfigDict(strict=False)

    daemon_version: str
    daemon_os: str = ""          # was os_platform — fixed to match endpoint usage
    tool_name: str = ""
    tools_active: list[str] = Field(default_factory=list)


class HeartbeatResponse(BaseModel):
    """Response for POST /api/v1/telemetry/heartbeat."""

    status: str = "ok"
    workspace_id: int
    prompt_logging_enabled: bool
    server_time: datetime


# ---------------------------------------------------------------------------
# Health check response (authenticated)
# ---------------------------------------------------------------------------

class TelemetryHealthResponse(BaseModel):
    """Response for GET /api/v1/telemetry/health."""

    status: str = "ok"
    workspace_id: str
    prompt_logging_enabled: bool
    last_event_received: datetime | None = None
    events_today: int = 0
    active_tools: list[str] = Field(default_factory=list)
    recommendations_pending: int = 0
