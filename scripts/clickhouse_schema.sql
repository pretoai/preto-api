-- ClickHouse schema for LLM request analytics
-- High-performance time-series data storage for cost tracking

-- Main LLM requests table
CREATE TABLE IF NOT EXISTS llm_requests (
    -- Request Identification
    request_id String,
    workspace_id UInt32,
    api_key_prefix String,

    -- Timestamps (partitioned by date for performance)
    timestamp DateTime64(3, 'UTC'),
    date Date DEFAULT toDate(timestamp),

    -- Model Information
    provider String,  -- openai, anthropic, google, cohere
    model String,     -- gpt-4, claude-3-opus, etc.

    -- Request Details
    feature String,   -- chat, completion, embedding, etc.
    prompt_tokens UInt32,
    completion_tokens UInt32,
    total_tokens UInt32,

    -- Costs (in cents, stored as UInt32 for precision)
    prompt_cost_cents UInt32,
    completion_cost_cents UInt32,
    total_cost_cents UInt32,

    -- User Context
    end_user_id String DEFAULT '',

    -- Response Metadata
    status UInt16,        -- HTTP status code
    latency_ms UInt32,    -- Response time
    error_message String DEFAULT '',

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
    count() as request_count,
    sum(prompt_tokens) as total_prompt_tokens,
    sum(completion_tokens) as total_completion_tokens,
    sum(total_tokens) as total_tokens,
    sum(prompt_cost_cents) as total_prompt_cost_cents,
    sum(completion_cost_cents) as total_completion_cost_cents,
    sum(total_cost_cents) as total_cost_cents,
    avg(latency_ms) as avg_latency_ms,
    countIf(status >= 400) as error_count
FROM llm_requests
GROUP BY workspace_id, date, hour, provider, model, feature;

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_workspace_date ON llm_requests (workspace_id, date) TYPE minmax GRANULARITY 4;
CREATE INDEX IF NOT EXISTS idx_model ON llm_requests (model) TYPE bloom_filter GRANULARITY 4;
CREATE INDEX IF NOT EXISTS idx_provider ON llm_requests (provider) TYPE bloom_filter GRANULARITY 4;
CREATE INDEX IF NOT EXISTS idx_end_user ON llm_requests (end_user_id) TYPE bloom_filter GRANULARITY 4;

-- Table for storing prompts/completions (only if logging enabled)
CREATE TABLE IF NOT EXISTS llm_prompts (
    request_id String,
    workspace_id UInt32,
    timestamp DateTime64(3, 'UTC'),
    date Date DEFAULT toDate(timestamp),

    prompt String,
    completion String,

    -- TTL for automatic deletion based on retention policy
    deleted_at DateTime64(3, 'UTC') DEFAULT NULL

) ENGINE = MergeTree()
PARTITION BY toYYYYMM(date)
ORDER BY (workspace_id, request_id, timestamp)
TTL deleted_at
SETTINGS index_granularity = 8192;
