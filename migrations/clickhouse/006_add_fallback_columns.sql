-- Migration 006: Add cross-provider fallback tracking columns to llm_requests
-- Tracks when a request was retried on a different provider after the primary failed.
-- MergeTree ADD COLUMN is metadata-only (no data rewrite) — safe on live tables.

ALTER TABLE llm_requests
    ADD COLUMN IF NOT EXISTS fallback_used Bool DEFAULT false,
    ADD COLUMN IF NOT EXISTS original_provider String DEFAULT '',
    ADD COLUMN IF NOT EXISTS fallback_provider String DEFAULT '';

-- Index for fallback analytics queries
CREATE INDEX IF NOT EXISTS idx_fallback_used ON llm_requests (fallback_used) TYPE bloom_filter GRANULARITY 4;
