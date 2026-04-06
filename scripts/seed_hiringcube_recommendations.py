#!/usr/bin/env python3
"""Seed Gemini-specific recommendations for HiringCube's workspace.

This script:
1. Signs up / logs in as hiringcube-playground@example.com to get (or create) the workspace
2. Inserts 4 Gemini-specific demo recommendations directly into the DB

Usage:
    cd preto-api
    python scripts/seed_hiringcube_recommendations.py

Prerequisites:
    - preto-api running on http://localhost:8000 (for workspace creation)
    - DATABASE_URL configured in .env
"""

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))


# ---------------------------------------------------------------------------
# Workspace bootstrap (REST-based, same pattern as setup_workspaces.py)
# ---------------------------------------------------------------------------

import os

HIRINGCUBE_EMAIL = "hiringcube-playground@example.com"
HIRINGCUBE_PASSWORD = "PlaygroundTest123!"
HIRINGCUBE_NAME = "HiringCube"
BASE_URL = os.environ.get("PRETO_API_URL", "http://localhost:8000")


def get_or_create_workspace() -> int:
    """Login or signup to get HiringCube workspace_id."""
    client = httpx.Client(base_url=BASE_URL, timeout=30.0)

    try:
        # Try signup first
        signup_resp = client.post(
            "/api/v1/auth/signup",
            json={"email": HIRINGCUBE_EMAIL, "password": HIRINGCUBE_PASSWORD, "name": HIRINGCUBE_NAME},
        )

        already_exists = (
            signup_resp.status_code == 409
            or (signup_resp.status_code in (400, 500) and "already registered" in signup_resp.text.lower())
        )

        if already_exists:
            print(f"  User {HIRINGCUBE_EMAIL} already exists — logging in...")
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": HIRINGCUBE_EMAIL, "password": HIRINGCUBE_PASSWORD},
            )
            login_resp.raise_for_status()
            auth_data = login_resp.json()
        else:
            signup_resp.raise_for_status()
            auth_data = signup_resp.json()

        workspace_id = auth_data.get("workspace_id")

        print(f"  Workspace ID: {workspace_id}")
        return int(workspace_id)

    finally:
        client.close()


# ---------------------------------------------------------------------------
# Recommendation definitions
# ---------------------------------------------------------------------------

def build_recommendations(workspace_id: int) -> list[dict]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=30)

    return [
        # -------------------------------------------------------------------
        # Rule 22 — Gemini Thinking Token Waste
        # -------------------------------------------------------------------
        {
            "workspace_id": workspace_id,
            "type": "gemini_thinking_token_waste",
            "title": "Disable Thinking on Deterministic Extraction Features",
            "description": (
                "Your three Flash extraction features (resume-parse-layer-1, layer-2, layer-3) "
                "have Gemini 2.5 Flash thinking enabled by default. "
                "For structured JSON extraction tasks, thinking adds no quality — the answer is deterministic. "
                "Across the last 30 days, an average of 45% of total tokens per request were thinking overhead "
                "(avg prompt: 800 tokens, avg output: ~200 tokens, avg total: ~1 450 tokens). "
                "A one-line API change eliminates this waste entirely."
            ),
            "estimated_savings_cents_monthly": 3_200,   # ~$32/month
            "estimated_savings_percentage": 44,
            "evidence": {
                "affected_features": [
                    "resume-parse-layer-1",
                    "resume-parse-layer-2",
                    "resume-parse-layer-3",
                ],
                "model": "gemini-2.5-flash",
                "avg_prompt_tokens": 800,
                "avg_completion_tokens": 210,
                "avg_total_tokens": 1450,
                "thinking_overhead_tokens_avg": 440,
                "thinking_overhead_pct": 45,
                "sample_requests_analyzed": 1_800,
                "rule_id": 22,
            },
            "implementation_guide": (
                "Add `thinking` disabled flag to every chat completion call for your extraction features:\n\n"
                "```python\n"
                "response = client.chat.completions.create(\n"
                "    model=\"gemini-2.5-flash\",\n"
                "    messages=messages,\n"
                "    extra_body={\"thinking\": {\"type\": \"disabled\"}},  # <-- add this\n"
                ")\n"
                "```\n\n"
                "Apply to: resume-parse-layer-1, resume-parse-layer-2, resume-parse-layer-3.\n"
                "Do NOT apply to qpk-scoring — Pro's reasoning is valuable for QPK judgment calls."
            ),
            "implementation_difficulty": "easy",
            "status": "active",
            "expires_at": expires,
        },

        # -------------------------------------------------------------------
        # Rule 20 — Gemini Flash → Flash-Lite Downgrade
        # -------------------------------------------------------------------
        {
            "workspace_id": workspace_id,
            "type": "gemini_flash_lite_downgrade",
            "title": "Downgrade Flash Extraction Layers to Gemini 2.5 Flash-Lite",
            "description": (
                "Your resume-parse-layer-1, layer-2, and layer-3 features use Gemini 2.5 Flash "
                "($0.30/$2.50 per 1M input/output tokens). "
                "All three produce compact, structured JSON — outputs average under 300 tokens. "
                "For this output profile, Gemini 2.5 Flash-Lite ($0.10/$0.40 per 1M) "
                "delivers identical extraction quality at 67% less on input and 84% less on output. "
                "Combined with disabling thinking (Rule 22), this reduces Flash-tier costs by over 75%."
            ),
            "estimated_savings_cents_monthly": 5_100,   # ~$51/month combined (after thinking fix)
            "estimated_savings_percentage": 72,
            "evidence": {
                "affected_features": [
                    "resume-parse-layer-1",
                    "resume-parse-layer-2",
                    "resume-parse-layer-3",
                ],
                "current_model": "gemini-2.5-flash",
                "recommended_model": "gemini-2.5-flash-lite",
                "current_input_cost_per_1m": 0.30,
                "recommended_input_cost_per_1m": 0.10,
                "current_output_cost_per_1m": 2.50,
                "recommended_output_cost_per_1m": 0.40,
                "input_cost_reduction_pct": 67,
                "output_cost_reduction_pct": 84,
                "avg_output_tokens": 285,
                "task_type": "structured_extraction",
                "rule_id": 20,
            },
            "implementation_guide": (
                "Change the model name on your three extraction features:\n\n"
                "```python\n"
                "# Before\n"
                "model = \"gemini-2.5-flash\"\n\n"
                "# After\n"
                "model = \"gemini-2.5-flash-lite\"\n"
                "```\n\n"
                "Recommended validation steps:\n"
                "1. Run Flash-Lite on a 100-resume sample and compare parsed JSON output field-by-field.\n"
                "2. Measure field accuracy on name, skills, experience years, and education.\n"
                "3. If accuracy is acceptable (expected: >99% for deterministic extraction), promote to production.\n\n"
                "Combine with Rule 22 (disable thinking) for maximum savings."
            ),
            "implementation_difficulty": "easy",
            "status": "active",
            "expires_at": expires,
        },

        # -------------------------------------------------------------------
        # Rule 23 — Gemini Context Caching Signal
        # -------------------------------------------------------------------
        {
            "workspace_id": workspace_id,
            "type": "gemini_context_caching_signal",
            "title": "Cache Shared System Prompt Prefixes Across All Features",
            "description": (
                "Analysis of your last 30 days of requests shows that ~30% of your average prompt "
                "is shared static content: output schema definitions, formatting instructions, and base task descriptions. "
                "This static prefix is re-sent on every single request. "
                "Google's Context Caching API charges 75% less on cached tokens vs fresh input tokens. "
                "Uploading your static prefix once and referencing a cache key eliminates redundant token costs "
                "across all four HiringCube features."
            ),
            "estimated_savings_cents_monthly": 4_800,   # ~$48/month
            "estimated_savings_percentage": 28,
            "evidence": {
                "affected_features": [
                    "resume-parse-layer-1",
                    "resume-parse-layer-2",
                    "resume-parse-layer-3",
                    "qpk-scoring",
                ],
                "shared_prefix_pct": 30,
                "avg_total_prompt_tokens": 800,
                "avg_cacheable_tokens": 240,
                "cached_token_discount_pct": 75,
                "estimated_monthly_requests": 90_000,
                "rule_id": 23,
            },
            "implementation_guide": (
                "Split each feature's system prompt into a cacheable static prefix and a dynamic per-request suffix.\n\n"
                "**Step 1 — Create the cache:**\n"
                "```python\n"
                "import google.generativeai as genai\n\n"
                "cache = genai.caching.CachedContent.create(\n"
                "    model=\"gemini-2.5-flash-lite\",\n"
                "    contents=[{\"role\": \"user\", \"parts\": [{\"text\": STATIC_SYSTEM_PROMPT}]}],\n"
                "    ttl=datetime.timedelta(hours=24),\n"
                "    display_name=\"hiringcube-extraction-schema\",\n"
                ")\n"
                "cache_name = cache.name  # store this\n"
                "```\n\n"
                "**Step 2 — Reference the cache on each call:**\n"
                "```python\n"
                "model = genai.GenerativeModel.from_cached_content(cached_content=cache)\n"
                "response = model.generate_content(resume_text)\n"
                "```\n\n"
                "Static prefix = output schema + field descriptions + formatting rules.\n"
                "Dynamic portion = the actual resume text (changes per request).\n\n"
                "Note: Context Caching requires using the native Gemini SDK, not the OpenAI-compat endpoint."
            ),
            "implementation_difficulty": "medium",
            "status": "active",
            "expires_at": expires,
        },

        # -------------------------------------------------------------------
        # Rule 21 — Gemini Batch API Opportunity
        # -------------------------------------------------------------------
        {
            "workspace_id": workspace_id,
            "type": "gemini_batch_api_opportunity",
            "title": "Switch QPK Scoring (Gemini 2.5 Pro) to Batch API",
            "description": (
                "Your qpk-scoring feature uses Gemini 2.5 Pro for quality-potential-knowledge evaluation. "
                "Median request latency is 2.4 seconds — Pro's deep reasoning at work. "
                "However, QPK scoring is inherently async: recruiters upload candidates and review scores later, "
                "not in real-time. You are paying for synchronous latency that your product workflow doesn't require. "
                "Google's Batch API processes identical requests in off-peak capacity at 50% of the standard price, "
                "with results delivered within 24 hours. "
                "This is the highest-ROI single change for your Pro inference costs."
            ),
            "estimated_savings_cents_monthly": 10_300,   # ~$103/month on Pro
            "estimated_savings_percentage": 50,
            "evidence": {
                "feature": "qpk-scoring",
                "model": "gemini-2.5-pro",
                "median_latency_ms": 2_400,
                "p95_latency_ms": 4_100,
                "workflow_type": "async_review",
                "batch_price_reduction_pct": 50,
                "current_input_cost_per_1m": 1.25,
                "current_output_cost_per_1m": 10.00,
                "batch_input_cost_per_1m": 0.625,
                "batch_output_cost_per_1m": 5.00,
                "estimated_monthly_requests": 30_000,
                "rule_id": 21,
            },
            "implementation_guide": (
                "Replace synchronous qpk-scoring calls with the Gemini Batch API.\n\n"
                "**Step 1 — Submit a batch job:**\n"
                "```python\n"
                "import google.generativeai as genai\n\n"
                "batch = genai.BatchJob.create(\n"
                "    model=\"gemini-2.5-pro\",\n"
                "    src=genai.BatchJobSource(\n"
                "        requests=[\n"
                "            {\"contents\": [{\"role\": \"user\", \"parts\": [{\"text\": build_qpk_prompt(resume, job_req)}]}]}\n"
                "            for resume, job_req in candidates\n"
                "        ]\n"
                "    ),\n"
                ")\n"
                "batch_id = batch.name  # store for polling\n"
                "```\n\n"
                "**Step 2 — Poll for completion (or use a webhook):**\n"
                "```python\n"
                "batch = genai.BatchJob.get(batch_id)\n"
                "if batch.state == \"JOB_STATE_SUCCEEDED\":\n"
                "    results = batch.get_results()\n"
                "```\n\n"
                "**Product change required:** QPK score should be shown as 'Processing...' in the UI "
                "until the batch completes (typically under 1 hour for your volumes). "
                "Email/webhook notification when scores are ready is a good UX addition."
            ),
            "implementation_difficulty": "medium",
            "status": "active",
            "expires_at": expires,
        },
    ]


# ---------------------------------------------------------------------------
# DB insertion
# ---------------------------------------------------------------------------

async def insert_recommendations(workspace_id: int) -> None:
    import json
    from app.core.database import get_db_context
    from sqlalchemy import text

    recs = build_recommendations(workspace_id)

    async with get_db_context() as db:
        # Detect which optional columns exist so we stay compatible with
        # prod DBs that haven't run every migration yet.
        col_check = await db.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'recommendations'"
        ))
        existing_cols = {r[0] for r in col_check.fetchall()}

        # Delete existing active recs for this workspace
        del_result = await db.execute(
            text("DELETE FROM recommendations WHERE workspace_id = :ws AND status = 'active'"),
            {"ws": workspace_id},
        )
        deleted = del_result.rowcount
        if deleted:
            print(f"  Removed {deleted} existing active recommendation(s).")

        for rec in recs:
            # Build INSERT using only columns present in the actual DB schema
            rec_copy = {k: v for k, v in rec.items() if k in existing_cols}
            # Serialize dict fields to JSON string
            if "evidence" in rec_copy and isinstance(rec_copy["evidence"], dict):
                rec_copy["evidence"] = json.dumps(rec_copy["evidence"])

            cols = ", ".join(rec_copy.keys())
            placeholders = ", ".join(f":{k}" for k in rec_copy.keys())
            await db.execute(
                text(f"INSERT INTO recommendations ({cols}) VALUES ({placeholders})"),
                rec_copy,
            )

        await db.commit()
        print(f"  Inserted {len(recs)} recommendations.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def main() -> None:
    print("\n" + "=" * 60)
    print("HiringCube — Gemini Recommendation Seed")
    print("=" * 60)

    print("\n[1/2] Resolving HiringCube workspace...")
    workspace_id = get_or_create_workspace()

    print("\n[2/2] Inserting recommendations...")
    await insert_recommendations(workspace_id)

    print("\n" + "=" * 60)
    print(f"Done. 4 recommendations seeded for workspace {workspace_id}.")
    print("Open the Recommendations page in preto-web to view them.")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
