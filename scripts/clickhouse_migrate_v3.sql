-- ClickHouse migration v3
-- Adds environment column to llm_requests, updates llm_metrics_hourly MV.
-- Run via: make migrate-clickhouse SQL=scripts/clickhouse_migrate_v3.sql
--
-- Backward-compatible: existing rows get environment = '' (default).

ALTER TABLE llm_requests
    ADD COLUMN IF NOT EXISTS environment String DEFAULT '';

-- DROP + CREATE is required when the MV SELECT list changes.
DROP VIEW IF EXISTS llm_metrics_hourly;

CREATE MATERIALIZED VIEW llm_metrics_hourly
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

-- Index for environment filter queries
CREATE INDEX IF NOT EXISTS idx_environment ON llm_requests (environment) TYPE bloom_filter GRANULARITY 4;
