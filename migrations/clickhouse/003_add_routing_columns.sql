-- Migration 003: Add routing tracking columns to llm_requests
-- MergeTree ADD COLUMN is metadata-only (no data rewrite) — safe on live tables

ALTER TABLE llm_requests
    ADD COLUMN IF NOT EXISTS model_requested String DEFAULT '',
    ADD COLUMN IF NOT EXISTS model_routed String DEFAULT '',
    ADD COLUMN IF NOT EXISTS routing_applied Bool DEFAULT false,
    ADD COLUMN IF NOT EXISTS routing_action String DEFAULT '',
    ADD COLUMN IF NOT EXISTS routing_reason String DEFAULT '',
    ADD COLUMN IF NOT EXISTS routing_confidence Float32 DEFAULT 0.0;

-- Index for routing analytics queries
CREATE INDEX IF NOT EXISTS idx_routing_applied ON llm_requests (routing_applied) TYPE bloom_filter GRANULARITY 4;
