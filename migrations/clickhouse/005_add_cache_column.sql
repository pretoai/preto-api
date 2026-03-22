-- Migration 005: Add cache_hit column to llm_requests
-- Tracks whether a response was served from the exact-match cache.
-- MergeTree ADD COLUMN is metadata-only (no data rewrite) — safe on live tables.

ALTER TABLE llm_requests
    ADD COLUMN IF NOT EXISTS cache_hit Bool DEFAULT false;

-- Index for cache analytics queries
CREATE INDEX IF NOT EXISTS idx_cache_hit ON llm_requests (cache_hit) TYPE bloom_filter GRANULARITY 4;
