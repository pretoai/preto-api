-- ClickHouse schema for LLM request analytics
-- High-performance time-series data storage for cost tracking

-- Main LLM requests table
CREATE TABLE IF NOT EXISTS llm_requests (
    -- Request Identification
    request_id String,
    workspace_id UInt32,
    api_key_id UInt32 DEFAULT 0,   -- preto_api_keys.id (enables per-key analytics)

    -- Timestamps (partitioned by date for performance)
    timestamp DateTime64(3, 'UTC'),
    date Date DEFAULT toDate(timestamp),

    -- Model Information
    provider String,  -- openai, anthropic, nvidia
    model String,     -- gpt-4o, claude-3-opus, etc.

    -- Request Details
    feature String,              -- X-Preto-Feature tag (e.g. "customer-chat")
    end_user_id String DEFAULT '', -- X-Preto-User-Id value
    environment String DEFAULT '', -- X-Preto-Environment value (e.g. "production")
    prompt_tokens UInt32,
    completion_tokens UInt32,
    total_tokens UInt32,

    -- Costs (in cents, stored as UInt32 for precision)
    prompt_cost_cents UInt32,
    completion_cost_cents UInt32,
    total_cost_cents UInt32,

    -- Response Metadata
    status UInt16,           -- HTTP status code
    latency_ms UInt32,       -- Total response time (ms)
    ttfb_ms UInt32 DEFAULT 0,-- Time to first byte, streaming only (ms)
    error_message String DEFAULT '',
    is_streaming Bool DEFAULT false,

    -- Privacy (prompts/completions stored separately if enabled)
    prompt_hash String DEFAULT '',
    completion_hash String DEFAULT ''

) ENGINE = MergeTree()
PARTITION BY toYYYYMM(date)
ORDER BY (workspace_id, date, timestamp)
SETTINGS index_granularity = 8192;

-- Materialized view for hourly aggregations (for performance)
CREATE MATERIALIZED VIEW IF NOT EXISTS llm_metrics_hourly
ENGINE = SummingMergeTree()
PARTITION BY toYYYYMM(date)
ORDER BY (workspace_id, date, hour, provider, model)
AS SELECT
    workspace_id,
    toDate(timestamp) as date,
    toHour(timestamp) as hour,
    provider,
    model,
    feature,
    environment,
    count() as request_count,
    sum(prompt_tokens) as total_prompt_tokens,
    sum(completion_tokens) as total_completion_tokens,
    sum(total_tokens) as total_tokens,
    sum(prompt_cost_cents) as total_prompt_cost_cents,
    sum(completion_cost_cents) as total_completion_cost_cents,
    sum(total_cost_cents) as total_cost_cents,
    avg(latency_ms) as avg_latency_ms,
    avgIf(ttfb_ms, is_streaming) as avg_ttfb_ms,
    countIf(status >= 400) as error_count,
    countIf(is_streaming) as streaming_count
FROM llm_requests
GROUP BY workspace_id, date, hour, provider, model, feature, environment;

-- Migration: add end_user_id to existing tables (safe to re-run — IF NOT EXISTS)
ALTER TABLE llm_requests ADD COLUMN IF NOT EXISTS end_user_id String DEFAULT '';

-- Migration: add environment column (safe to re-run — IF NOT EXISTS)
ALTER TABLE llm_requests ADD COLUMN IF NOT EXISTS environment String DEFAULT '';

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_workspace_date ON llm_requests (workspace_id, date) TYPE minmax GRANULARITY 4;
CREATE INDEX IF NOT EXISTS idx_model ON llm_requests (model) TYPE bloom_filter GRANULARITY 4;
CREATE INDEX IF NOT EXISTS idx_provider ON llm_requests (provider) TYPE bloom_filter GRANULARITY 4;
CREATE INDEX IF NOT EXISTS idx_end_user ON llm_requests (end_user_id) TYPE bloom_filter GRANULARITY 4;
CREATE INDEX IF NOT EXISTS idx_environment ON llm_requests (environment) TYPE bloom_filter GRANULARITY 4;

-- Table for storing prompts/completions (only if logging enabled)
CREATE TABLE IF NOT EXISTS llm_prompts (
    request_id String,
    workspace_id UInt32,
    timestamp DateTime64(3, 'UTC'),
    date Date DEFAULT toDate(timestamp),

    prompt String,
    completion String,

    -- TTL: rows where deleted_at is set to a real time are deleted after that time.
    -- Default is far future (effectively never) — TTL requires non-nullable DateTime.
    deleted_at DateTime('UTC') DEFAULT toDateTime('2999-12-31 00:00:00', 'UTC')

) ENGINE = MergeTree()
PARTITION BY toYYYYMM(date)
ORDER BY (workspace_id, request_id, timestamp)
TTL deleted_at
SETTINGS index_granularity = 8192;
