-- Migration 010: Recreate llm_metrics_hourly with Phase 2 ICP columns
-- Adds: input_characters sum, context_utilization avg/p95/high-count
-- WARNING: DROP + recreate causes a brief data gap. Run during low-traffic period.

-- Step 1: Record current timestamp before dropping (manual)
-- SELECT now()

-- Step 2: Drop existing materialized view
DROP TABLE IF EXISTS llm_metrics_hourly;

-- Step 3: Recreate with Phase 2 columns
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
    countIf(is_streaming) as streaming_count,
    -- Routing aggregations
    countIf(routing_applied = true) as routed_request_count,
    countIf(routing_applied = true AND status < 400) as routed_success_count,
    countIf(routing_applied = false AND status >= 400) as baseline_error_count,
    countIf(routing_applied = true AND status >= 400) as routed_error_count,
    -- Phase 2: TTS character billing
    sum(input_characters) as total_input_characters,
    -- Phase 2: Context window utilization
    avg(context_utilization_pct) as avg_context_utilization_pct,
    quantile(0.95)(context_utilization_pct) as p95_context_utilization_pct,
    countIf(context_utilization_pct > 80) as high_context_utilization_count
FROM llm_requests
GROUP BY workspace_id, date, hour, provider, model, feature, environment;

-- Step 4 (run manually after recreation to backfill):
-- INSERT INTO llm_metrics_hourly
-- SELECT
--     workspace_id, toDate(timestamp) as date, toHour(timestamp) as hour,
--     provider, model, feature, environment,
--     count(), sum(prompt_tokens), sum(completion_tokens), sum(total_tokens),
--     sum(prompt_cost_cents), sum(completion_cost_cents), sum(total_cost_cents),
--     avg(latency_ms), avgIf(ttfb_ms, is_streaming), countIf(status >= 400),
--     countIf(is_streaming),
--     countIf(routing_applied = true), countIf(routing_applied = true AND status < 400),
--     countIf(routing_applied = false AND status >= 400), countIf(routing_applied = true AND status >= 400),
--     sum(input_characters),
--     avg(context_utilization_pct), quantile(0.95)(context_utilization_pct),
--     countIf(context_utilization_pct > 80)
-- FROM llm_requests
-- WHERE timestamp >= toDateTime('{step1_timestamp}')
-- GROUP BY workspace_id, date, hour, provider, model, feature, environment;
