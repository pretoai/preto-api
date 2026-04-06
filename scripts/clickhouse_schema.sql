-- ClickHouse schema for Preto.ai LLM request analytics
--
-- This file is the canonical bootstrapping schema for fresh installs.
-- It is executed by scripts/setup_clickhouse.py during initial setup.
--
-- Schema ownership: preto-proxy owns all ClickHouse schema changes.
-- Incremental migrations live in preto-proxy/migrations/clickhouse/.
-- This file reflects the consolidated final state of those migrations:
--   001_create_llm_requests.sql       (base table)
--   002_create_metrics_hourly.sql     (initial views — superseded)
--   003_add_routing_columns.sql       (DROP + full recreate with all columns)
--   004_recreate_metrics_hourly.sql   (routing + TTS + context aggs)
--   005_agent_run_summary.sql         (agent run aggregation view)
--   009_request_trace.sql             (per-stage timestamps + headers + encrypted prompt)
--
-- When you add a new proxy migration, update this file to match.

-- ─────────────────────────────────────────────────────────────────────────────
-- Table: llm_requests
-- One row per proxied API request. Written exclusively by preto-proxy.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS llm_requests (
    -- Identity
    request_id          String              NOT NULL,   -- UUID as string
    workspace_id        UInt32              NOT NULL,   -- numeric workspace ID
    api_key_id          UInt32              DEFAULT 0,

    -- Timing
    timestamp           DateTime64(3, 'UTC') NOT NULL,  -- request arrival time

    -- Provider / model
    provider            LowCardinality(String) NOT NULL,
    model               LowCardinality(String) NOT NULL,  -- actual model used (post-routing)
    feature             String              DEFAULT '',   -- X-Preto-Feature header
    end_user_id         String              DEFAULT '',   -- X-Preto-User-Id header
    environment         LowCardinality(String) DEFAULT '', -- X-Preto-Environment header

    -- Token usage
    prompt_tokens       UInt32              DEFAULT 0,
    completion_tokens   UInt32              DEFAULT 0,
    total_tokens        UInt32              DEFAULT 0,

    -- Cost (integer cents — divide by 100 for USD in application layer)
    prompt_cost_cents       UInt32          DEFAULT 0,
    completion_cost_cents   UInt32          DEFAULT 0,
    total_cost_cents        UInt32          DEFAULT 0,

    -- HTTP / performance
    status              UInt16              DEFAULT 0,   -- HTTP status code (200, 429, 500 …)
    latency_ms          UInt32              DEFAULT 0,
    ttfb_ms             UInt32              DEFAULT 0,   -- time-to-first-byte (streaming only)

    -- Request content
    error_message       String              DEFAULT '',
    prompt_hash         String              DEFAULT '',
    is_streaming        Bool                DEFAULT false,

    -- Routing (Phase 1)
    model_requested     LowCardinality(String) DEFAULT '',  -- model the client originally requested
    model_routed        LowCardinality(String) DEFAULT '',  -- model proxy substituted (empty if no routing)
    routing_applied     Bool                DEFAULT false,
    routing_action      LowCardinality(String) DEFAULT '',  -- 'routed'|'simulated'|'skipped_*'
    routing_reason      String              DEFAULT '',
    routing_confidence  Float32             DEFAULT 0,

    -- Caching
    cache_hit           Bool                DEFAULT false,

    -- Provider fallback
    fallback_used       Bool                DEFAULT false,
    original_provider   LowCardinality(String) DEFAULT '',
    fallback_provider   LowCardinality(String) DEFAULT '',

    -- PII detection
    pii_detected_count  UInt16              DEFAULT 0,

    -- TTS / audio (Phase 2 — ICP Gap 1)
    -- For TTS requests this holds character count; for LLM requests it is 0.
    input_characters    UInt32              DEFAULT 0,

    -- Agent run tracking (Phase 2 — ICP Gap 4)
    agent_run_id        String              DEFAULT '',  -- X-Preto-Agent-Run-Id header value

    -- Context window utilization (Phase 2 — ICP Gap 5)
    -- Percentage 0–100: prompt_tokens / model_context_window * 100
    context_utilization_pct Float32         DEFAULT 0,

    -- Request Trace (migration 009)
    -- Per-stage timestamps: milliseconds relative to request start. 0.0 = stage was skipped.
    ts_auth_completed_ms        Float64     DEFAULT 0.0,
    ts_pii_masking_started_ms   Float64     DEFAULT 0.0,
    ts_pii_masking_completed_ms Float64     DEFAULT 0.0,
    ts_upstream_sent_ms         Float64     DEFAULT 0.0,
    ts_upstream_received_ms     Float64     DEFAULT 0.0,
    ts_response_forwarded_ms    Float64     DEFAULT 0.0,
    -- Client and upstream response headers (JSON, auth values redacted to "[REDACTED]")
    request_headers_json        Nullable(String),
    response_headers_json       Nullable(String),
    -- Original prompt before PII masking, AES-256-GCM encrypted. NULL when PII mode != enforce.
    prompt_content_original_encrypted Nullable(String),
    -- Gap 3.2: Gemini context-length tiered pricing (2x rate above 200K tokens)
    long_context_pricing_applied UInt8              DEFAULT 0

) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (workspace_id, timestamp, request_id)
TTL timestamp + INTERVAL 90 DAY
SETTINGS index_granularity = 8192;

-- Indexes for common filter patterns
CREATE INDEX IF NOT EXISTS idx_workspace   ON llm_requests (workspace_id)    TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_model       ON llm_requests (model)            TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_provider    ON llm_requests (provider)         TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_prompt_hash ON llm_requests (prompt_hash)      TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_feature     ON llm_requests (feature)          TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_end_user    ON llm_requests (end_user_id)      TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_environment ON llm_requests (environment)      TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_agent_run   ON llm_requests (agent_run_id)     TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_routing     ON llm_requests (routing_applied)  TYPE bloom_filter GRANULARITY 1;
CREATE INDEX IF NOT EXISTS idx_cache_hit   ON llm_requests (cache_hit)        TYPE bloom_filter GRANULARITY 1;

-- ─────────────────────────────────────────────────────────────────────────────
-- Table: llm_prompts
-- Prompt and completion text stored separately from llm_requests so that
-- it can be independently TTL-deleted for GDPR compliance.
-- Written by preto-proxy pipeline.go:writePrompts() for workspaces with
-- prompt logging enabled.
--
-- Deletion: the Python API's delete_disabled_prompts_task sets
-- deleted_at = now() for rows in workspaces that opt out of prompt logging.
-- ClickHouse TTL then physically removes those rows once deleted_at has passed.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS llm_prompts (
    request_id      String              NOT NULL,
    workspace_id    UInt32              NOT NULL,
    timestamp       DateTime64(3, 'UTC') NOT NULL,
    prompt          String              DEFAULT '',
    completion      String              DEFAULT '',

    -- GDPR: set to now() via Python API to schedule row for deletion.
    -- Default far-future value means rows survive until explicitly marked.
    deleted_at      DateTime('UTC')     DEFAULT toDateTime('2999-12-31 00:00:00', 'UTC')

) ENGINE = MergeTree()
PARTITION BY toYYYYMM(timestamp)
ORDER BY (workspace_id, timestamp, request_id)
TTL deleted_at
SETTINGS index_granularity = 8192;

CREATE INDEX IF NOT EXISTS idx_prompts_workspace ON llm_prompts (workspace_id) TYPE bloom_filter GRANULARITY 1;

-- ─────────────────────────────────────────────────────────────────────────────
-- Materialized view: llm_metrics_hourly
-- Pre-aggregated hourly metrics for fast dashboard queries.
-- SummingMergeTree automatically sums numeric columns on background merges.
-- Note: avg() is NOT used here — store sum+count, compute avg in app layer.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE MATERIALIZED VIEW IF NOT EXISTS llm_metrics_hourly
ENGINE = SummingMergeTree()
PARTITION BY toYYYYMM(hour_timestamp)
ORDER BY (workspace_id, provider, model, feature, environment, hour_timestamp)
AS
SELECT
    workspace_id,
    provider,
    model,
    model_requested,
    feature,
    environment,
    toStartOfHour(timestamp)    AS hour_timestamp,

    -- Volume
    count()                     AS request_count,

    -- Token aggregations
    sum(prompt_tokens)          AS total_prompt_tokens,
    sum(completion_tokens)      AS total_completion_tokens,
    sum(total_tokens)           AS total_tokens,

    -- Cost aggregations
    sum(total_cost_cents)               AS total_cost_cents,
    sum(prompt_cost_cents)              AS total_prompt_cost_cents,
    sum(completion_cost_cents)          AS total_completion_cost_cents,

    -- TTS / audio aggregations (ICP Gap 1)
    sum(input_characters)               AS total_input_characters,

    -- HTTP status breakdown
    countIf(status >= 200 AND status < 300)  AS success_count,
    countIf(status >= 400)                   AS error_count,
    countIf(status = 429)                    AS rate_limit_count,

    -- Routing aggregations
    countIf(routing_applied = true)          AS routed_requests,
    sum(total_cost_cents * toUInt32(routing_applied)) AS routed_cost_cents,

    -- Cache aggregations
    countIf(cache_hit = true)                AS cache_hit_count,

    -- Streaming
    countIf(is_streaming = true)             AS streaming_count,

    -- Performance (sum+count; compute avg as sum/request_count in app)
    sum(toUInt64(latency_ms))           AS sum_latency_ms,
    sum(toUInt64(ttfb_ms))              AS sum_ttfb_ms,
    max(latency_ms)                     AS max_latency_ms,

    -- PII
    sum(toUInt32(pii_detected_count))   AS total_pii_detected,

    -- Context window utilization (ICP Gap 5)
    sum(toFloat64(context_utilization_pct)) AS sum_context_utilization_pct,
    countIf(context_utilization_pct > 80)   AS high_context_utilization_count

FROM llm_requests
GROUP BY
    workspace_id,
    provider,
    model,
    model_requested,
    feature,
    environment,
    hour_timestamp;

-- ─────────────────────────────────────────────────────────────────────────────
-- Materialized view: llm_metrics_daily
-- Same as hourly but grouped by day for long-term trend queries (>7 days).
-- ─────────────────────────────────────────────────────────────────────────────
CREATE MATERIALIZED VIEW IF NOT EXISTS llm_metrics_daily
ENGINE = SummingMergeTree()
PARTITION BY toYYYYMM(day_timestamp)
ORDER BY (workspace_id, provider, model, feature, environment, day_timestamp)
AS
SELECT
    workspace_id,
    provider,
    model,
    model_requested,
    feature,
    environment,
    toStartOfDay(timestamp)     AS day_timestamp,

    count()                     AS request_count,
    sum(prompt_tokens)          AS total_prompt_tokens,
    sum(completion_tokens)      AS total_completion_tokens,
    sum(total_tokens)           AS total_tokens,
    sum(total_cost_cents)               AS total_cost_cents,
    sum(prompt_cost_cents)              AS total_prompt_cost_cents,
    sum(completion_cost_cents)          AS total_completion_cost_cents,
    sum(input_characters)               AS total_input_characters,
    countIf(status >= 200 AND status < 300)  AS success_count,
    countIf(status >= 400)                   AS error_count,
    countIf(status = 429)                    AS rate_limit_count,
    countIf(routing_applied = true)          AS routed_requests,
    sum(total_cost_cents * toUInt32(routing_applied)) AS routed_cost_cents,
    countIf(cache_hit = true)                AS cache_hit_count,
    countIf(is_streaming = true)             AS streaming_count,
    sum(toUInt64(latency_ms))           AS sum_latency_ms,
    max(latency_ms)                     AS max_latency_ms,
    sum(toUInt32(pii_detected_count))   AS total_pii_detected,
    sum(toFloat64(context_utilization_pct)) AS sum_context_utilization_pct,
    countIf(context_utilization_pct > 80)   AS high_context_utilization_count

FROM llm_requests
GROUP BY
    workspace_id,
    provider,
    model,
    model_requested,
    feature,
    environment,
    day_timestamp;

-- ─────────────────────────────────────────────────────────────────────────────
-- Materialized view: agent_run_summary  (Phase 2 — ICP Gap 4)
-- Per-agent-run cost and request aggregations.
-- Query using Merge() functions — see preto-proxy/migrations/clickhouse/005.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE MATERIALIZED VIEW IF NOT EXISTS agent_run_summary
ENGINE = AggregatingMergeTree()
PARTITION BY toYYYYMM(minState(timestamp))
ORDER BY (workspace_id, agent_run_id)
AS SELECT
    workspace_id,
    agent_run_id,
    minState(timestamp)             AS started_at,
    maxState(timestamp)             AS ended_at,
    countState()                    AS request_count,
    sumState(total_cost_cents)      AS total_cost_cents,
    sumState(prompt_tokens)         AS total_prompt_tokens,
    sumState(completion_tokens)     AS total_completion_tokens,
    groupUniqArrayState(model)      AS models_used,
    groupUniqArrayState(provider)   AS providers_used,
    anyState(feature)               AS feature_tag
FROM llm_requests
WHERE agent_run_id != ''
GROUP BY workspace_id, agent_run_id;
