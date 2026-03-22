-- Migration 009: Agent run summary materialized view
-- Aggregates per-request data into agent run level summaries

CREATE MATERIALIZED VIEW IF NOT EXISTS agent_run_summary
ENGINE = AggregatingMergeTree()
PARTITION BY toYYYYMM(started_at)
ORDER BY (workspace_id, agent_run_id)
SETTINGS allow_nullable_key = 1
AS SELECT
    workspace_id,
    agent_run_id,
    min(timestamp) as started_at,
    max(timestamp) as ended_at,
    count() as request_count,
    sum(total_cost_cents) as total_cost_cents,
    sum(prompt_tokens) as total_prompt_tokens,
    sum(completion_tokens) as total_completion_tokens,
    groupUniqArrayArray(arrayMap(x -> x, [model])) as models_used,
    groupUniqArrayArray(arrayMap(x -> x, [provider])) as providers_used,
    any(feature) as feature_tag
FROM llm_requests
WHERE agent_run_id IS NOT NULL AND agent_run_id != ''
GROUP BY workspace_id, agent_run_id;
