-- Migration 008: Add Phase 2 ICP columns to llm_requests
-- New columns: input_characters (TTS billing), agent_run_id (agent tracking),
-- context_utilization_pct (context window analysis)

ALTER TABLE llm_requests ADD COLUMN IF NOT EXISTS input_characters UInt32 DEFAULT 0;
ALTER TABLE llm_requests ADD COLUMN IF NOT EXISTS agent_run_id Nullable(String);
ALTER TABLE llm_requests ADD COLUMN IF NOT EXISTS context_utilization_pct Nullable(Float32);

-- Bloom filter index on agent_run_id for efficient lookups
CREATE INDEX IF NOT EXISTS idx_agent_run_id ON llm_requests (agent_run_id) TYPE bloom_filter GRANULARITY 4;
