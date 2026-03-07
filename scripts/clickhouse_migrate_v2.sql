-- ClickHouse migration v2
-- Adds api_key_id, ttfb_ms, is_streaming columns to llm_requests.
-- Run via: make migrate-clickhouse (or paste into clickhouse-client -d preto_analytics)
--
-- These are backward-compatible ALTER TABLE ADD COLUMN statements.
-- Existing rows will get the DEFAULT value for each new column.

ALTER TABLE llm_requests
    ADD COLUMN IF NOT EXISTS api_key_id  UInt32  DEFAULT 0,
    ADD COLUMN IF NOT EXISTS ttfb_ms     UInt32  DEFAULT 0,
    ADD COLUMN IF NOT EXISTS is_streaming Bool   DEFAULT false;

-- Drop the old materialized view and recreate with new columns.
-- DROP + CREATE is required in ClickHouse when the SELECT list changes.
DROP VIEW IF EXISTS llm_metrics_hourly;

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
    avgIf(ttfb_ms, is_streaming) as avg_ttfb_ms,
    countIf(status >= 400) as error_count,
    countIf(is_streaming) as streaming_count
FROM llm_requests
GROUP BY workspace_id, date, hour, provider, model, feature;
