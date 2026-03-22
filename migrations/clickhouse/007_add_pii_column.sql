-- Migration 007: Add PII detection count column to llm_requests
-- Tracks the number of PII entities detected and masked per request.
-- MergeTree ADD COLUMN is metadata-only (no data rewrite) — safe on live tables.

ALTER TABLE llm_requests
    ADD COLUMN IF NOT EXISTS pii_detected_count UInt16 DEFAULT 0;
