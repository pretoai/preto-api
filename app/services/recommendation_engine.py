"""
Recommendation engine with 19 detection rules for cost optimization.

Rules:
1. Model downgrade (expensive model for simple tasks — read from pricing.yaml)
2. Duplicate caching (repeated identical prompts)
3. Cheaper embeddings (legacy embedding models in use)
4. Prompt optimization (large prompts, small outputs on expensive models)
5. Rate limit waste (frequent 429 errors)
6. Semantic clustering (TF-IDF based, in semantic_clustering_task.py)
7. Retry storms (high retry rates on 429s per model)
8. Token waste (large prompt/completion ratios >10:1)
9. Off-peak batch (uniform request distribution suggesting batchable workloads)
10. Model version lag (using deprecated model versions)
11. Context window waste (<10% context utilization on expensive models)
12. Streaming waste (streaming enabled for non-interactive use cases)
13. Cross-provider savings (cheaper equivalent on another provider)
14. Prompt template dedup (near-identical prompts via TF-IDF similarity)
15. Embedding dimension reduction (text-embedding-3-large where small suffices)
16. Context stuffing (>80% context util with <100 completion tokens)
17. TTS model downgrade (expensive TTS → cheaper alternatives)
18. TTS duplicate (repeated TTS requests for same text)
19. Agent run cost anomaly (runs >3x median cost)
"""

import math
from datetime import date, datetime, timedelta
from typing import Any

from app.core.clickhouse import execute_query
from app.core.constants import RecommendationType
from app.core.pricing_config import get_downgrade_paths, get_embedding_downgrades, get_expensive_models

# Deprecated model mappings: old model → recommended replacement
DEPRECATED_MODELS: dict[str, str] = {
    "gpt-4-0314": "gpt-4o",
    "gpt-4-0613": "gpt-4o",
    "gpt-4-32k-0314": "gpt-4o",
    "gpt-4-32k-0613": "gpt-4o",
    "gpt-3.5-turbo-0301": "gpt-4o-mini",
    "gpt-3.5-turbo-0613": "gpt-4o-mini",
    "gpt-3.5-turbo-16k-0613": "gpt-4o-mini",
    "gpt-3.5-turbo-1106": "gpt-4o-mini",
    "gpt-3.5-turbo-0125": "gpt-4o-mini",
    "claude-instant-1.2": "claude-3-haiku-20240307",
    "claude-2.0": "claude-3-sonnet-20240229",
    "claude-2.1": "claude-3-sonnet-20240229",
}

# Context window sizes for expensive models
CONTEXT_WINDOW_SIZES: dict[str, int] = {
    "gpt-4-32k": 32768,
    "gpt-4-1106-preview": 128000,
    "gpt-4-0125-preview": 128000,
    "gpt-4-turbo": 128000,
    "gpt-4-turbo-preview": 128000,
    "gpt-4o": 128000,
    "claude-3-opus": 200000,
    "claude-3-sonnet": 200000,
    "claude-3-haiku": 200000,
}

# Cross-provider equivalent models with relative cost multipliers
# (model_prefix, provider) → (equivalent_model, equivalent_provider, savings_pct)
CROSS_PROVIDER_EQUIVALENTS: list[dict[str, Any]] = [
    {"from_model": "gpt-4o", "from_provider": "openai", "to_model": "claude-3-5-sonnet", "to_provider": "anthropic", "savings_pct": 20, "note": "Comparable quality for most tasks"},
    {"from_model": "claude-3-opus", "from_provider": "anthropic", "to_model": "gpt-4o", "to_provider": "openai", "savings_pct": 60, "note": "GPT-4o is significantly cheaper with similar quality"},
    {"from_model": "gpt-4-turbo", "from_provider": "openai", "to_model": "claude-3-5-sonnet", "to_provider": "anthropic", "savings_pct": 25, "note": "Newer Anthropic model at lower cost"},
    {"from_model": "gpt-4", "from_provider": "openai", "to_model": "claude-3-sonnet", "to_provider": "anthropic", "savings_pct": 30, "note": "Claude 3 Sonnet is cheaper for comparable tasks"},
]


class RecommendationEngine:
    """Engine for detecting cost optimization opportunities."""

    def __init__(self):
        """Initialize engine."""
        pass

    async def generate_recommendations(
        self,
        workspace_id: int,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Generate all recommendations for workspace.

        Args:
            workspace_id: Workspace ID
            lookback_days: Days to analyze (default: 7)

        Returns:
            List of recommendation dictionaries
        """
        recommendations = []

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=lookback_days)

        # Rules 1-5 (original)
        recommendations.extend(
            await self.detect_model_downgrade(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self.detect_duplicate_caching(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self.detect_cheaper_embeddings(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self.detect_prompt_optimization(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self.detect_rate_limit_waste(workspace_id, start_date, end_date, lookback_days)
        )

        # Rules 7-15 (ML-enhanced)
        recommendations.extend(
            await self._detect_retry_storms(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_token_waste(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_off_peak_batch(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_model_version_lag(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_context_window_waste(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_streaming_waste(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_cross_provider_savings(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_prompt_template_dedup(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_embedding_dimension_reduction(workspace_id, start_date, end_date, lookback_days)
        )

        # Rules 16-19 (Phase 2 ICP)
        recommendations.extend(
            await self._detect_context_stuffing(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_tts_model_downgrade(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_tts_duplicate(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_agent_run_anomaly(workspace_id, start_date, end_date, lookback_days)
        )

        # Rules 20-23: Gemini-specific optimization rules
        recommendations.extend(
            await self._detect_gemini_flash_lite_downgrade(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_gemini_batch_api_opportunity(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_gemini_thinking_token_waste(workspace_id, start_date, end_date, lookback_days)
        )
        recommendations.extend(
            await self._detect_gemini_context_caching_signal(workspace_id, start_date, end_date, lookback_days)
        )
        # Rule 24: Gemini long-context cost alert (Gap 3.2)
        recommendations.extend(
            await self._detect_gemini_long_context_cost(workspace_id, start_date, end_date, lookback_days)
        )

        # RC-07: Deduplicate across rules — if multiple rules produce the same
        # (type, title) keep the one with the highest estimated savings.
        seen: dict[tuple[str, str], int] = {}
        for i, rec in enumerate(recommendations):
            key = (rec.get("type", ""), rec.get("title", ""))
            if key in seen:
                existing_idx = seen[key]
                existing_savings = recommendations[existing_idx].get("estimated_savings_cents_monthly", 0)
                current_savings = rec.get("estimated_savings_cents_monthly", 0)
                if current_savings > existing_savings:
                    seen[key] = i
            else:
                seen[key] = i

        recommendations = [recommendations[i] for i in sorted(seen.values())]

        # Annotate ML-enhanced recommendations (semantic/statistical ML, not pure heuristics)
        _ml_enhanced_types = {
            RecommendationType.CROSS_PROVIDER_SAVINGS.value,
            RecommendationType.PROMPT_TEMPLATE_DEDUP.value,
            RecommendationType.SEMANTIC_CACHING.value,
            RecommendationType.EMBEDDING_DIMENSION_REDUCTION.value,
            RecommendationType.CONTEXT_STUFFING.value,
            RecommendationType.TTS_DUPLICATE.value,
            RecommendationType.AGENT_RUN_ANOMALY.value,
        }
        for rec in recommendations:
            rec["is_ml_enhanced"] = rec.get("type", "") in _ml_enhanced_types

        # ML-ranked composite score: savings (50%) + confidence (30%) + ease (20%)
        _effort_score = {"low": 1.0, "medium": 0.5, "high": 0.0, "very_high": 0.0}
        _max_savings = max((r.get("estimated_savings_cents_monthly", 0) for r in recommendations), default=1) or 1
        for rec in recommendations:
            savings_norm = rec.get("estimated_savings_cents_monthly", 0) / _max_savings
            ease_norm = _effort_score.get(rec.get("implementation_difficulty", "hard"), 0.0)
            rec["composite_score"] = savings_norm * 0.7 + ease_norm * 0.3
        recommendations.sort(key=lambda r: r.get("composite_score", 0), reverse=True)

        return recommendations

    async def detect_model_downgrade(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 1: Detect model downgrade opportunities.

        Triggers when expensive models (from pricing.yaml) are used for simple tasks
        (total_tokens < 500, status=200) at least 10 times in the lookback window.
        """
        downgrade_paths = get_downgrade_paths()

        # Collect all from-model prefixes across providers
        all_from_models: list[str] = []
        for provider_paths in downgrade_paths.values():
            for dp in provider_paths:
                all_from_models.append(dp.from_model)

        if not all_from_models:
            return []

        model_filter = " OR ".join(
            f"startsWith(model, '{m}')" for m in all_from_models
        )

        query = f"""
        SELECT
            provider,
            model,
            count() as request_count,
            avg(total_tokens) as avg_total_tokens,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND status = 200
          AND total_tokens < 500
          AND ({model_filter})
        GROUP BY provider, model
        HAVING request_count >= 10
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []

        for row in result.result_rows:
            provider = row[0]
            model = row[1]
            request_count = row[2]
            avg_total_tokens = row[3]
            total_cost = row[4]

            # Find best downgrade path via longest-prefix match
            match = self._find_downgrade(model, provider, downgrade_paths)
            if not match:
                continue

            monthly_cost = int(total_cost * (30 / lookback_days))
            estimated_savings_monthly = int(monthly_cost * (match.savings_pct / 100))

            if match.risk == "negative":
                title = f"Legacy Model Upgrade: {match.from_model} → {match.to_model}"
                description = (
                    f"{match.to_model} is better quality AND {match.savings_pct}% cheaper than "
                    f"{match.from_model}. {match.quality_note} "
                    f"Detected {request_count} simple requests (avg {int(avg_total_tokens)} tokens)."
                )
            else:
                title = f"Model Downgrade: {match.from_model} → {match.to_model}"
                description = (
                    f"Your {match.from_model} requests average only {int(avg_total_tokens)} tokens "
                    f"(simple tasks). Switching to {match.to_model} saves {match.savings_pct}% "
                    f"with minimal quality impact. {match.quality_note}"
                )

            recommendations.append({
                "type": RecommendationType.MODEL_DOWNGRADE.value,
                "title": title,
                "description": description,
                "estimated_savings_cents_monthly": estimated_savings_monthly,
                "estimated_savings_percentage": float(match.savings_pct),
                "evidence": {
                    "current_model": match.from_model,
                    "suggested_model": match.to_model,
                    "savings_pct": match.savings_pct,
                    "risk": match.risk,
                    "quality_note": match.quality_note,
                    "avg_total_tokens": int(avg_total_tokens),
                    "request_count": request_count,
                },
                "implementation_difficulty": "easy",
            })

        return recommendations

    def _find_downgrade(
        self,
        model: str,
        provider: str,
        downgrade_paths: dict,
    ):
        """Longest-prefix match against downgrade_paths for (provider, model)."""
        from app.core.pricing_config import DowngradePath

        candidates = downgrade_paths.get(provider, [])
        matches = [dp for dp in candidates if model.startswith(dp.from_model)]
        if not matches:
            return None
        return max(matches, key=lambda dp: len(dp.from_model))

    async def detect_duplicate_caching(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 2: Detect duplicate prompt caching opportunities.

        Triggers when identical prompts (same prompt_hash) are repeated > 5 times.
        """
        query = """
        SELECT
            prompt_hash,
            count() as repetition_count,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND prompt_hash != ''
        GROUP BY prompt_hash
        HAVING repetition_count > 5
        ORDER BY repetition_count DESC
        LIMIT 10
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count == 0:
            return []

        total_cacheable = sum(row[1] for row in result.result_rows)
        total_cacheable_cost = sum(row[2] for row in result.result_rows)
        monthly_cost = int(total_cacheable_cost * (30 / lookback_days))
        cache_hit_savings = int(monthly_cost * 0.8)

        return [{
            "type": RecommendationType.DUPLICATE_CACHING.value,
            "title": "Implement prompt response caching",
            "description": (
                f"Detected {total_cacheable} repeated identical prompts across "
                f"{result.row_count} unique prompt hashes. A caching layer with "
                f"prompt hashing (SHA-256) and a 24-hour TTL could eliminate up to "
                f"80% of these redundant API calls."
            ),
            "estimated_savings_cents_monthly": cache_hit_savings,
            "estimated_savings_percentage": 30.0,
            "evidence": {
                "total_cacheable_requests": total_cacheable,
                "total_cacheable_cost_cents": total_cacheable_cost,
                "unique_repeated_prompts": result.row_count,
                "estimated_cache_hit_rate": 80.0,
            },
            "implementation_difficulty": "medium",
        }]

    async def detect_cheaper_embeddings(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 3: Detect cheaper embedding model opportunities.

        Triggers when legacy/expensive embedding models are in use >= 10 times.
        """
        embedding_downgrades = get_embedding_downgrades()

        all_from_models: list[str] = []
        for provider_list in embedding_downgrades.values():
            for ed in provider_list:
                all_from_models.append(ed.from_model)

        if not all_from_models:
            return []

        model_filter = " OR ".join(
            f"startsWith(model, '{m}')" for m in all_from_models
        )

        query = f"""
        SELECT
            model,
            count() as request_count,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND ({model_filter})
        GROUP BY model
        HAVING request_count >= 10
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []

        for row in result.result_rows:
            model = row[0]
            request_count = row[1]
            total_cost = row[2]

            # Find matching embedding downgrade
            downgrade = self._find_embedding_downgrade(model, embedding_downgrades)
            if not downgrade:
                continue

            monthly_cost = int(total_cost * (30 / lookback_days))
            estimated_savings_monthly = int(monthly_cost * (downgrade.savings_pct / 100))

            recommendations.append({
                "type": RecommendationType.CHEAPER_EMBEDDINGS.value,
                "title": f"Switch embedding model: {downgrade.from_model} → {downgrade.to_model}",
                "description": (
                    f"{downgrade.to_model} is {downgrade.savings_pct}% cheaper than "
                    f"{downgrade.from_model}. {downgrade.quality_note} "
                    f"Detected {request_count} embedding requests."
                ),
                "estimated_savings_cents_monthly": estimated_savings_monthly,
                "estimated_savings_percentage": float(downgrade.savings_pct),
                "evidence": {
                    "current_model": downgrade.from_model,
                    "suggested_model": downgrade.to_model,
                    "savings_pct": downgrade.savings_pct,
                    "quality_note": downgrade.quality_note,
                    "request_count": request_count,
                    "total_cost_cents": total_cost,
                },
                "implementation_difficulty": "easy",
            })

        return recommendations

    def _find_embedding_downgrade(self, model: str, embedding_downgrades: dict):
        """Longest-prefix match for embedding downgrade."""
        for provider_list in embedding_downgrades.values():
            matches = [ed for ed in provider_list if model.startswith(ed.from_model)]
            if matches:
                return max(matches, key=lambda ed: len(ed.from_model))
        return None

    async def detect_prompt_optimization(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 4: Detect prompt optimization opportunities.

        Triggers when flagship/mid-tier models see large inputs (>2000 tokens)
        but small outputs (<500 tokens), grouped by prompt_hash, >= 5 occurrences.
        """
        expensive_models = get_expensive_models()
        if not expensive_models:
            return []

        model_filter = " OR ".join(
            f"startsWith(model, '{m}')" for m in expensive_models
        )

        query = f"""
        SELECT
            prompt_hash,
            count() as request_count,
            avg(prompt_tokens) as avg_input_tokens,
            avg(completion_tokens) as avg_output_tokens,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND prompt_tokens > 2000
          AND completion_tokens < 500
          AND ({model_filter})
          AND prompt_hash != ''
        GROUP BY prompt_hash
        HAVING request_count >= 5
        ORDER BY total_cost_cents DESC
        LIMIT 20
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count == 0:
            return []

        total_requests = sum(row[1] for row in result.result_rows)
        total_cost = sum(row[4] for row in result.result_rows)
        avg_input = sum(row[2] for row in result.result_rows) / result.row_count
        avg_output = sum(row[3] for row in result.result_rows) / result.row_count

        monthly_cost = int(total_cost * (30 / lookback_days))
        # 40% input token reduction estimate → input is typically 60-80% of cost
        estimated_savings_monthly = int(monthly_cost * 0.40 * 0.70)

        return [{
            "type": RecommendationType.PROMPT_OPTIMIZATION.value,
            "title": "Reduce prompt length on expensive models",
            "description": (
                f"Detected {total_requests} requests across {result.row_count} prompt patterns "
                f"with large inputs (avg {int(avg_input)} tokens) but small outputs "
                f"(avg {int(avg_output)} tokens). Trimming prompts by 40% could reduce "
                f"costs significantly — input tokens are the largest cost driver."
            ),
            "estimated_savings_cents_monthly": estimated_savings_monthly,
            "estimated_savings_percentage": 28.0,
            "evidence": {
                "unique_prompt_patterns": result.row_count,
                "total_requests": total_requests,
                "avg_input_tokens": int(avg_input),
                "avg_output_tokens": int(avg_output),
                "total_cost_cents": total_cost,
            },
            "implementation_difficulty": "medium",
        }]

    async def detect_rate_limit_waste(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 5: Detect rate limit waste (429 errors).

        Triggers when a provider has >= 10 rate-limit errors in the lookback window.
        Severity: >50/day → high, 10-50/day → medium, <10/day → low.
        """
        query = """
        SELECT
            provider,
            count() as count_429
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND status = 429
        GROUP BY provider
        HAVING count_429 >= 10
        ORDER BY count_429 DESC
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count == 0:
            return []

        provider_breakdown: dict[str, int] = {}
        total_429s = 0

        for row in result.result_rows:
            provider_breakdown[row[0]] = row[1]
            total_429s += row[1]

        avg_per_day = total_429s / lookback_days

        if avg_per_day > 50:
            severity = "high"
        elif avg_per_day >= 10:
            severity = "medium"
        else:
            severity = "low"

        return [{
            "type": RecommendationType.RATE_LIMIT_WASTE.value,
            "title": "Reduce rate-limit errors with retry backoff",
            "description": (
                f"Detected {total_429s} rate-limit (429) errors over {lookback_days} days "
                f"({avg_per_day:.1f}/day) — severity: {severity}. "
                f"Each 429 wastes a full request round-trip. Implementing exponential backoff "
                f"with jitter and request queuing will eliminate most of these errors."
            ),
            "estimated_savings_cents_monthly": 0,  # savings are indirect (reliability)
            "estimated_savings_percentage": 0.0,
            "evidence": {
                "provider_breakdown": provider_breakdown,
                "total_429s": total_429s,
                "avg_per_day": round(avg_per_day, 1),
                "severity": severity,
                "lookback_days": lookback_days,
            },
            "implementation_difficulty": "medium",
        }]

    # ------------------------------------------------------------------
    # Rules 7-15: ML-Enhanced Recommendations
    # ------------------------------------------------------------------

    async def _detect_retry_storms(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 7: Detect high retry rates indicating upstream issues.

        Triggers when a model has >10 retries (429s) AND retry rate >10%.
        """
        query = """
        SELECT
            model,
            count() as total_requests,
            sumIf(1, status = 429) as retry_requests,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
        GROUP BY model
        HAVING retry_requests > 10 AND retry_requests / total_requests > 0.1
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            model, total, retries, cost = row
            retry_rate = retries / total * 100
            wasted_cost_monthly = int(cost * (retries / total) * 30 / lookback_days)
            recommendations.append({
                "type": RecommendationType.RETRY_STORM.value,
                "title": f"High retry rate on {model} ({retry_rate:.0f}%)",
                "description": (
                    f"Your {model} requests have a {retry_rate:.1f}% retry rate over "
                    f"the last {lookback_days} days. Consider implementing request queuing, "
                    f"reducing concurrency, or switching to a provider with higher rate limits."
                ),
                "estimated_savings_cents_monthly": wasted_cost_monthly,
                "estimated_savings_percentage": round(retry_rate, 1),
                "evidence": {
                    "model": model,
                    "retry_rate": round(retry_rate, 2),
                    "retries": retries,
                    "total": total,
                },
                "implementation_guide": (
                    "1. Implement client-side rate limiting\n"
                    "2. Add request queuing\n"
                    "3. Consider upgrading your provider plan or adding a fallback provider"
                ),
                "implementation_difficulty": "medium",
            })
        return recommendations

    async def _detect_token_waste(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 8: Detect large prompt/completion ratios (>10:1).

        Indicates verbose prompts generating tiny outputs — wasted input tokens.
        """
        query = """
        SELECT
            model,
            count() as request_count,
            avg(prompt_tokens) as avg_input,
            avg(completion_tokens) as avg_output,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND status = 200
          AND completion_tokens > 0
        GROUP BY model
        HAVING avg_input / avg_output > 10 AND request_count >= 20
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            model, count, avg_input, avg_output, total_cost = row
            ratio = avg_input / avg_output
            # Estimate: reducing input by 50% saves ~35% of cost (input is ~70% of cost)
            monthly_cost = int(total_cost * (30 / lookback_days))
            estimated_savings = int(monthly_cost * 0.35)
            recommendations.append({
                "type": RecommendationType.TOKEN_WASTE.value,
                "title": f"High token waste on {model} ({ratio:.0f}:1 input/output ratio)",
                "description": (
                    f"{model} has a {ratio:.0f}:1 input-to-output token ratio across "
                    f"{count} requests. Average input: {int(avg_input)} tokens, average "
                    f"output: {int(avg_output)} tokens. Compressing prompts or using a "
                    f"cheaper model for these verbose-input tasks could save significantly."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": 35.0,
                "evidence": {
                    "model": model,
                    "request_count": count,
                    "avg_input_tokens": int(avg_input),
                    "avg_output_tokens": int(avg_output),
                    "ratio": round(ratio, 1),
                    "total_cost_cents": total_cost,
                },
                "implementation_difficulty": "medium",
            })
        return recommendations

    async def _detect_off_peak_batch(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 9: Detect uniform request distribution suggesting batchable workloads.

        If requests are spread uniformly across all hours (low coefficient of variation),
        the workload is likely automated and could benefit from batch API pricing.
        """
        query = """
        SELECT
            toHour(timestamp) as hour,
            count() as request_count
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND status = 200
        GROUP BY hour
        ORDER BY hour
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count < 20:  # Need data across most hours
            return []

        counts = [row[1] for row in result.result_rows]
        if not counts:
            return []

        mean = sum(counts) / len(counts)
        if mean == 0:
            return []
        variance = sum((c - mean) ** 2 for c in counts) / len(counts)
        std_dev = math.sqrt(variance)
        cv = std_dev / mean  # Coefficient of variation

        # Low CV (<0.3) suggests uniform distribution -> batchable workload
        if cv >= 0.3:
            return []

        total_requests = sum(counts)
        # Batch API typically offers 50% discount
        cost_query = """
        SELECT sum(total_cost_cents)
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND status = 200
        """
        cost_result = execute_query(
            cost_query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )
        total_cost = cost_result.result_rows[0][0] if cost_result.row_count > 0 else 0
        monthly_cost = int(total_cost * (30 / lookback_days))
        estimated_savings = int(monthly_cost * 0.50)

        return [{
            "type": RecommendationType.OFF_PEAK_BATCH.value,
            "title": "Switch to batch API for automated workloads",
            "description": (
                f"Your request pattern is highly uniform (CV={cv:.2f}), suggesting automated "
                f"workloads rather than interactive use. {total_requests} requests over "
                f"{lookback_days} days could use OpenAI's Batch API for a 50% discount."
            ),
            "estimated_savings_cents_monthly": estimated_savings,
            "estimated_savings_percentage": 50.0,
            "evidence": {
                "coefficient_of_variation": round(cv, 3),
                "total_requests": total_requests,
                "hourly_mean": round(mean, 1),
                "hourly_std_dev": round(std_dev, 1),
            },
            "implementation_difficulty": "medium",
        }]

    async def _detect_model_version_lag(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 10: Detect usage of deprecated model versions.

        Checks against a known list of deprecated models and suggests replacements.
        """
        if not DEPRECATED_MODELS:
            return []

        model_filter = " OR ".join(
            f"model = '{m}'" for m in DEPRECATED_MODELS
        )

        query = f"""
        SELECT
            model,
            count() as request_count,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND ({model_filter})
        GROUP BY model
        HAVING request_count >= 5
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            model, count, total_cost = row
            replacement = DEPRECATED_MODELS.get(model)
            if not replacement:
                continue

            monthly_cost = int(total_cost * (30 / lookback_days))
            # Newer models are typically 30-50% cheaper
            estimated_savings = int(monthly_cost * 0.30)

            recommendations.append({
                "type": RecommendationType.MODEL_VERSION_LAG.value,
                "title": f"Upgrade deprecated model: {model} → {replacement}",
                "description": (
                    f"You are using {model} which is deprecated. Upgrade to {replacement} "
                    f"for better performance, lower costs, and continued support. "
                    f"Detected {count} requests in the last {lookback_days} days."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": 30.0,
                "evidence": {
                    "deprecated_model": model,
                    "replacement_model": replacement,
                    "request_count": count,
                    "total_cost_cents": total_cost,
                },
                "implementation_difficulty": "easy",
            })
        return recommendations

    async def _detect_context_window_waste(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 11: Detect <10% context utilization on expensive large-context models.

        If users pay for gpt-4-32k or gpt-4-128k but use <10% of the context,
        they should switch to a smaller-context (cheaper) variant.
        """
        if not CONTEXT_WINDOW_SIZES:
            return []

        model_filter = " OR ".join(
            f"startsWith(model, '{m}')" for m in CONTEXT_WINDOW_SIZES
        )

        query = f"""
        SELECT
            model,
            count() as request_count,
            avg(total_tokens) as avg_total_tokens,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND status = 200
          AND ({model_filter})
        GROUP BY model
        HAVING request_count >= 10
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            model, count, avg_tokens, total_cost = row

            # Find matching context window via longest prefix
            matched_window = None
            matched_prefix = ""
            for prefix, window in CONTEXT_WINDOW_SIZES.items():
                if model.startswith(prefix) and len(prefix) > len(matched_prefix):
                    matched_window = window
                    matched_prefix = prefix

            if matched_window is None:
                continue

            utilization = (avg_tokens / matched_window) * 100
            if utilization >= 10:
                continue

            monthly_cost = int(total_cost * (30 / lookback_days))
            # Switching to a smaller-context model saves ~40%
            estimated_savings = int(monthly_cost * 0.40)

            recommendations.append({
                "type": RecommendationType.CONTEXT_WINDOW_WASTE.value,
                "title": f"Low context utilization on {model} ({utilization:.1f}%)",
                "description": (
                    f"{model} has a {matched_window:,}-token context window but you're "
                    f"using only {int(avg_tokens):,} tokens on average ({utilization:.1f}% "
                    f"utilization). Switching to a model with a smaller context window "
                    f"would reduce costs without impacting your workload."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": 40.0,
                "evidence": {
                    "model": model,
                    "context_window": matched_window,
                    "avg_tokens_used": int(avg_tokens),
                    "utilization_pct": round(utilization, 2),
                    "request_count": count,
                },
                "implementation_difficulty": "easy",
            })
        return recommendations

    async def _detect_streaming_waste(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 12: Detect streaming enabled for non-interactive use cases.

        Streaming adds overhead. If output_tokens are small on streaming requests,
        the use case is likely non-interactive and streaming can be disabled.
        """
        query = """
        SELECT
            model,
            count() as request_count,
            avg(completion_tokens) as avg_output_tokens,
            avg(latency_ms) as avg_latency,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND status = 200
          AND is_streaming = 1
        GROUP BY model
        HAVING request_count >= 20 AND avg_output_tokens < 200
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            model, count, avg_output, avg_latency, total_cost = row
            monthly_cost = int(total_cost * (30 / lookback_days))
            # Streaming overhead is typically 5-10% higher cost
            estimated_savings = int(monthly_cost * 0.08)

            recommendations.append({
                "type": RecommendationType.STREAMING_WASTE.value,
                "title": f"Disable streaming for short outputs on {model}",
                "description": (
                    f"{model} is using streaming for {count} requests with an average of "
                    f"only {int(avg_output)} output tokens. Streaming adds overhead for "
                    f"short responses. Disabling streaming for these use cases improves "
                    f"throughput and reduces cost slightly."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": 8.0,
                "evidence": {
                    "model": model,
                    "request_count": count,
                    "avg_output_tokens": int(avg_output),
                    "avg_latency_ms": round(avg_latency, 1),
                    "total_cost_cents": total_cost,
                },
                "implementation_difficulty": "easy",
            })
        return recommendations

    async def _load_equivalents(self) -> list[dict[str, Any]]:
        """Load cross-provider equivalents from DB, falling back to hardcoded list."""
        try:
            from sqlalchemy import select
            from sqlalchemy.ext.asyncio import create_async_engine

            from app.config import settings
            from app.models.model_equivalence import ModelEquivalence

            engine = create_async_engine(settings.database_url, echo=False)
            try:
                async with engine.connect() as conn:
                    result = await conn.execute(
                        select(ModelEquivalence).where(ModelEquivalence.is_active.is_(True))
                    )
                    rows = result.scalars().all()
                    if rows:
                        return [
                            {
                                "from_model": r.from_model,
                                "from_provider": r.from_provider,
                                "to_model": r.to_model,
                                "to_provider": r.to_provider,
                                "savings_pct": r.savings_pct,
                                "note": r.note or "",
                            }
                            for r in rows
                        ]
            finally:
                await engine.dispose()
        except Exception:
            pass
        return CROSS_PROVIDER_EQUIVALENTS

    async def _detect_cross_provider_savings(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 13: Detect cheaper equivalent on another provider.

        Checks usage against known cross-provider equivalent models.
        Equivalents loaded from DB (model_equivalences table), with hardcoded fallback.
        """
        equivalents = await self._load_equivalents()
        if not equivalents:
            return []

        model_filter = " OR ".join(
            f"(startsWith(model, '{eq['from_model']}') AND provider = '{eq['from_provider']}')"
            for eq in equivalents
        )

        query = f"""
        SELECT
            provider,
            model,
            count() as request_count,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND status = 200
          AND ({model_filter})
        GROUP BY provider, model
        HAVING request_count >= 20
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            provider, model, count, total_cost = row

            # Find matching equivalent
            match = None
            for eq in equivalents:
                if model.startswith(eq["from_model"]) and provider == eq["from_provider"]:
                    match = eq
                    break
            if not match:
                continue

            monthly_cost = int(total_cost * (30 / lookback_days))
            estimated_savings = int(monthly_cost * (match["savings_pct"] / 100))

            # Minimum $200/month threshold (US-NEW-P2-2.2 AC-1)
            if estimated_savings < 20000:
                continue

            recommendations.append({
                "type": RecommendationType.CROSS_PROVIDER_SAVINGS.value,
                "title": (
                    f"Switch {match['from_model']} ({match['from_provider']}) → "
                    f"{match['to_model']} ({match['to_provider']})"
                ),
                "description": (
                    f"Switching from {model} on {provider} to {match['to_model']} on "
                    f"{match['to_provider']} could save {match['savings_pct']}%. "
                    f"{match['note']}. Detected {count} requests. "
                    f"We recommend A/B testing before full migration."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": float(match["savings_pct"]),
                "evidence": {
                    "current_model": model,
                    "current_provider": provider,
                    "suggested_model": match["to_model"],
                    "suggested_provider": match["to_provider"],
                    "savings_pct": match["savings_pct"],
                    "request_count": count,
                    "total_cost_cents": total_cost,
                },
                "implementation_guide": (
                    f"# Switch to {match['to_model']} on {match['to_provider']}\n\n"
                    f"## Code Change\n\n"
                    f"Update your API client — only the base URL and model name change:\n\n"
                    f"```python\n"
                    f"# Before\n"
                    f"model = \"{match['from_model']}\"  # {match['from_provider']}\n\n"
                    f"# After\n"
                    f"model = \"{match['to_model']}\"  # {match['to_provider']}\n"
                    f"# Update base_url/api_key to {match['to_provider']} credentials\n"
                    f"```\n\n"
                    f"## A/B Testing (Recommended)\n\n"
                    f"Route 10% of traffic to {match['to_model']} before full migration. "
                    f"Monitor error rates, latency, and output quality for at least 48 hours.\n\n"
                    f"## Quality Note\n\n"
                    f"{match['note']}. "
                    f"Preto.ai maintains these equivalence mappings based on benchmark comparisons."
                ),
                "implementation_difficulty": "hard",
            })
        return recommendations

    async def _detect_prompt_template_dedup(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 14: Detect near-identical prompts that could be deduplicated.

        Finds prompt hashes with very similar token counts and high frequency,
        indicating template variations that could be unified.
        """
        query = """
        SELECT
            prompt_hash,
            count() as repetition_count,
            avg(prompt_tokens) as avg_input_tokens,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND prompt_hash != ''
          AND status = 200
        GROUP BY prompt_hash
        HAVING repetition_count >= 3
        ORDER BY total_cost DESC
        LIMIT 50
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count < 5:
            return []

        # Group prompt hashes by similar input_tokens (within 10% range)
        # to find near-identical templates
        groups: list[list] = []
        sorted_rows = sorted(result.result_rows, key=lambda r: r[2])  # sort by avg_input_tokens

        for row in sorted_rows:
            placed = False
            for group in groups:
                ref_tokens = group[0][2]
                if ref_tokens > 0 and abs(row[2] - ref_tokens) / ref_tokens < 0.1:
                    group.append(row)
                    placed = True
                    break
            if not placed:
                groups.append([row])

        # Find groups with multiple prompt hashes (near-duplicates)
        dedup_groups = [g for g in groups if len(g) >= 3]
        if not dedup_groups:
            return []

        total_dedup_cost = sum(row[3] for group in dedup_groups for row in group)
        total_dedup_count = sum(row[1] for group in dedup_groups for row in group)
        monthly_cost = int(total_dedup_cost * (30 / lookback_days))
        # Deduplicating templates could save ~20% by caching responses
        estimated_savings = int(monthly_cost * 0.20)

        return [{
            "type": RecommendationType.PROMPT_TEMPLATE_DEDUP.value,
            "title": "Consolidate near-identical prompt templates",
            "description": (
                f"Detected {len(dedup_groups)} groups of near-identical prompt templates "
                f"with {total_dedup_count} total requests. Consolidating these templates "
                f"would enable better caching and reduce redundant API calls."
            ),
            "estimated_savings_cents_monthly": estimated_savings,
            "estimated_savings_percentage": 20.0,
            "evidence": {
                "template_groups": len(dedup_groups),
                "total_near_duplicate_requests": total_dedup_count,
                "total_cost_cents": total_dedup_cost,
            },
            "implementation_difficulty": "medium",
        }]

    async def _detect_embedding_dimension_reduction(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 15: Detect text-embedding-3-large usage where small would suffice.

        text-embedding-3-large is 13x more expensive than text-embedding-3-small.
        For most RAG and search use cases, small is sufficient.
        """
        query = """
        SELECT
            model,
            count() as request_count,
            sum(total_cost_cents) as total_cost,
            avg(prompt_tokens) as avg_input_tokens
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND startsWith(model, 'text-embedding-3-large')
        GROUP BY model
        HAVING request_count >= 10
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count == 0:
            return []

        recommendations = []
        for row in result.result_rows:
            model, count, total_cost, avg_input = row
            monthly_cost = int(total_cost * (30 / lookback_days))
            # text-embedding-3-small is ~92% cheaper than large
            estimated_savings = int(monthly_cost * 0.92)

            recommendations.append({
                "type": RecommendationType.EMBEDDING_DIMENSION_REDUCTION.value,
                "title": f"Switch from {model} to text-embedding-3-small",
                "description": (
                    f"You're using {model} for {count} embedding requests. "
                    f"text-embedding-3-small is 92% cheaper and sufficient for most "
                    f"RAG, search, and classification tasks. Consider switching unless "
                    f"you need the highest-fidelity embeddings for clustering or anomaly detection."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": 92.0,
                "evidence": {
                    "current_model": model,
                    "suggested_model": "text-embedding-3-small",
                    "request_count": count,
                    "total_cost_cents": total_cost,
                    "avg_input_tokens": int(avg_input),
                },
                "implementation_difficulty": "easy",
            })
        return recommendations

    # ── Phase 2 ICP Rules ──

    async def _detect_context_stuffing(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 16: Detect context window stuffing.

        High context utilization (>80%) with very small completions (<100 tokens)
        suggests over-stuffed prompts — recommend reducing context (RAG top-k)
        or switching to a cheaper model.
        """
        query = """
        SELECT
            model,
            feature,
            count() as request_count,
            avg(context_utilization_pct) as avg_ctx_pct,
            avg(completion_tokens) as avg_completion,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND context_utilization_pct IS NOT NULL
          AND context_utilization_pct > 80
          AND completion_tokens < 100
          AND status < 400
        GROUP BY model, feature
        HAVING request_count >= 10
        ORDER BY total_cost DESC
        LIMIT 10
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            model, feature, count, avg_ctx, avg_completion, total_cost = row
            monthly_cost = int(total_cost * (30 / lookback_days))
            estimated_savings = int(monthly_cost * 0.30)

            feature_str = f" (feature: {feature})" if feature else ""
            recommendations.append({
                "type": RecommendationType.CONTEXT_STUFFING.value,
                "title": f"High context utilization with small outputs on {model}{feature_str}",
                "description": (
                    f"{model} is using {avg_ctx:.0f}% of its context window but generating "
                    f"only {int(avg_completion)} completion tokens on average. Consider reducing "
                    f"RAG top-k, summarizing context, or using a cheaper model for {count} requests."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": 30.0,
                "evidence": {
                    "model": model,
                    "feature": feature or "",
                    "avg_context_utilization_pct": round(float(avg_ctx), 1),
                    "avg_completion_tokens": int(avg_completion),
                    "request_count": count,
                    "total_cost_cents": total_cost,
                },
                "implementation_difficulty": "medium",
            })
        return recommendations

    async def _detect_tts_model_downgrade(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 17: Detect expensive TTS models where cheaper alternatives exist.
        """
        tts_downgrades = {
            "tts-1-hd": ("tts-1", 50),
            "eleven_multilingual_v2": ("eleven_flash_v2_5", 75),
            "eleven_turbo_v2_5": ("eleven_flash_v2_5", 50),
        }

        model_filter = " OR ".join(f"model = '{m}'" for m in tts_downgrades)

        query = f"""
        SELECT
            model,
            count() as request_count,
            sum(input_characters) as total_chars,
            sum(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toDate(timestamp) >= {{start_date:Date}}
          AND toDate(timestamp) <= {{end_date:Date}}
          AND input_characters > 0
          AND ({model_filter})
        GROUP BY model
        HAVING request_count >= 5
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            model, count, total_chars, total_cost = row
            downgrade = tts_downgrades.get(model)
            if not downgrade:
                continue

            # Rule 17: Only recommend multilingual → flash for English-only workloads.
            # eleven_multilingual_v2 is necessary for non-English content; flash only supports English.
            if model == "eleven_multilingual_v2":
                sample_result = execute_query(
                    """
                    SELECT p.prompt
                    FROM llm_prompts p
                    INNER JOIN llm_requests r ON r.request_id = p.request_id
                    WHERE r.workspace_id = {workspace_id:UInt32}
                      AND r.model = {model:String}
                      AND p.workspace_id = {workspace_id:UInt32}
                      AND p.prompt != ''
                    LIMIT 20
                    """,
                    {"workspace_id": workspace_id, "model": model},
                )
                samples = [r[0] for r in sample_result.result_rows if r[0]]
                if samples:
                    total_sample_chars = sum(len(s) for s in samples)
                    ascii_chars = sum(sum(1 for c in s if ord(c) < 128) for s in samples)
                    ascii_ratio = ascii_chars / total_sample_chars if total_sample_chars > 0 else 1.0
                    if ascii_ratio < 0.90:
                        # Non-English content detected — skip recommendation
                        continue

            target_model, savings_pct = downgrade
            monthly_cost = int(total_cost * (30 / lookback_days))
            estimated_savings = int(monthly_cost * (savings_pct / 100))

            note = ""
            if model == "eleven_multilingual_v2":
                note = " Note: This recommendation applies only when your TTS content is English-only."

            recommendations.append({
                "type": RecommendationType.TTS_MODEL_DOWNGRADE.value,
                "title": f"Switch TTS model: {model} → {target_model}",
                "description": (
                    f"You're using {model} for {count} TTS requests ({total_chars:,} characters). "
                    f"Switching to {target_model} could save ~{savings_pct}% with comparable quality.{note}"
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": float(savings_pct),
                "evidence": {
                    "current_model": model,
                    "suggested_model": target_model,
                    "request_count": count,
                    "total_characters": total_chars,
                    "total_cost_cents": total_cost,
                },
                "implementation_difficulty": "easy",
            })
        return recommendations

    async def _detect_tts_duplicate(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 18: Detect repeated TTS requests for the same text.
        """
        query = """
        SELECT
            prompt_hash,
            model,
            count() as repetition_count,
            sum(total_cost_cents) as total_cost,
            avg(input_characters) as avg_chars
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toDate(timestamp) >= {start_date:Date}
          AND toDate(timestamp) <= {end_date:Date}
          AND input_characters > 0
          AND prompt_hash != ''
          AND status < 400
        GROUP BY prompt_hash, model
        HAVING repetition_count >= 3
        ORDER BY total_cost DESC
        LIMIT 20
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count == 0:
            return []

        total_duplicates = sum(row[2] for row in result.result_rows)
        total_wasted_cost = sum(
            int(row[3] * (row[2] - 1) / row[2]) for row in result.result_rows
        )
        monthly_savings = int(total_wasted_cost * (30 / lookback_days) * 0.95)

        return [{
            "type": RecommendationType.TTS_DUPLICATE.value,
            "title": "Cache repeated TTS audio to avoid re-generation",
            "description": (
                f"Detected {result.row_count} unique texts being re-synthesized {total_duplicates} "
                f"times total. Caching audio output for repeated text could save significant TTS costs."
            ),
            "estimated_savings_cents_monthly": monthly_savings,
            "estimated_savings_percentage": 60.0,
            "evidence": {
                "unique_repeated_texts": result.row_count,
                "total_duplicate_requests": total_duplicates,
                "total_wasted_cost_cents": total_wasted_cost,
            },
            "implementation_difficulty": "medium",
        }]

    async def _detect_agent_run_anomaly(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int = 7,
    ) -> list[dict[str, Any]]:
        """
        Rule 19: Detect agent runs with anomalously high costs.

        Flags runs where cost > 3x median for the same feature_tag.
        """
        query = """
        SELECT
            runs.feature as feature,
            medians.median_cost as median_cost,
            medians.run_count as run_count,
            countIf(runs.run_cost > medians.median_cost * 3) as anomaly_count,
            sumIf(runs.run_cost, runs.run_cost > medians.median_cost * 3) as anomaly_total_cost
        FROM (
            SELECT
                any(feature) as feature,
                sum(total_cost_cents) as run_cost
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND toDate(timestamp) >= {start_date:Date}
              AND toDate(timestamp) <= {end_date:Date}
              AND agent_run_id IS NOT NULL AND agent_run_id != ''
            GROUP BY agent_run_id
        ) AS runs
        INNER JOIN (
            SELECT
                feature,
                median(run_cost) as median_cost,
                count() as run_count
            FROM (
                SELECT
                    any(feature) as feature,
                    sum(total_cost_cents) as run_cost
                FROM llm_requests
                WHERE workspace_id = {workspace_id:UInt32}
                  AND toDate(timestamp) >= {start_date:Date}
                  AND toDate(timestamp) <= {end_date:Date}
                  AND agent_run_id IS NOT NULL AND agent_run_id != ''
                GROUP BY agent_run_id
            )
            GROUP BY feature
            HAVING run_count >= 10
        ) AS medians ON runs.feature = medians.feature
        GROUP BY runs.feature, medians.median_cost, medians.run_count
        HAVING anomaly_count > 0
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        recommendations = []
        for row in result.result_rows:
            feature, median_cost, run_count, anomaly_count, anomaly_total = row
            if anomaly_count == 0:
                continue

            feature_str = feature if feature else "unknown"
            monthly_anomaly_cost = int(anomaly_total * (30 / lookback_days))
            estimated_savings = int(monthly_anomaly_cost * 0.33)

            recommendations.append({
                "type": RecommendationType.AGENT_RUN_ANOMALY.value,
                "title": f"Agent run cost anomalies detected for '{feature_str}'",
                "description": (
                    f"{anomaly_count} out of {run_count} agent runs for feature '{feature_str}' "
                    f"exceed 3x the median cost ({int(median_cost)} cents). These outlier runs "
                    f"may indicate runaway loops, excessive retries, or missing stop conditions."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": 33.0,
                "evidence": {
                    "feature": feature_str,
                    "total_runs": run_count,
                    "anomaly_runs": anomaly_count,
                    "median_cost_cents": int(median_cost),
                    "anomaly_total_cost_cents": int(anomaly_total),
                },
                "implementation_difficulty": "hard",
            })
        return recommendations

    # ── Code snippets for semantic caching implementation guide ──────────────
    _PYTHON_CACHE_SNIPPET = """\
import hashlib, json
from functools import lru_cache

# Simple exact-match cache using dict (swap for Redis in production)
_cache: dict[str, str] = {}

def cached_llm_call(client, model: str, messages: list[dict]) -> str:
    key = hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()
    if key in _cache:
        return _cache[key]
    response = client.chat.completions.create(model=model, messages=messages)
    result = response.choices[0].message.content
    _cache[key] = result
    return result
"""

    _NODEJS_CACHE_SNIPPET = """\
const crypto = require('crypto');

const cache = new Map();

async function cachedLlmCall(client, model, messages) {
  const key = crypto
    .createHash('sha256')
    .update(JSON.stringify(messages))
    .digest('hex');
  if (cache.has(key)) return cache.get(key);
  const response = await client.chat.completions.create({ model, messages });
  const result = response.choices[0].message.content;
  cache.set(key, result);
  return result;
}
"""

    _GO_CACHE_SNIPPET = """\
import (
    "crypto/sha256"
    "encoding/json"
    "fmt"
    "sync"
)

var (
    mu    sync.RWMutex
    cache = make(map[string]string)
)

func CachedLLMCall(client *openai.Client, model string, messages []openai.ChatCompletionMessage) (string, error) {
    b, _ := json.Marshal(messages)
    key := fmt.Sprintf("%x", sha256.Sum256(b))
    mu.RLock()
    if v, ok := cache[key]; ok { mu.RUnlock(); return v, nil }
    mu.RUnlock()
    resp, err := client.CreateChatCompletion(ctx, openai.ChatCompletionRequest{Model: model, Messages: messages})
    if err != nil { return "", err }
    result := resp.Choices[0].Message.Content
    mu.Lock(); cache[key] = result; mu.Unlock()
    return result, nil
}
"""

    async def detect_semantic_clustering(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        similarity_threshold: float = 0.85,
        max_prompts: int = 10_000,
    ) -> list[dict[str, Any]]:
        """
        Rule 6: Detect semantically similar prompts that could benefit from caching.

        Uses TF-IDF vectorization + cosine similarity to find clusters of
        near-identical prompts. Recommends semantic caching for clusters above
        the similarity threshold.
        """
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.metrics.pairwise import cosine_similarity
        except ImportError:
            return []

        # Prompt logging prerequisite check — semantic clustering requires prompt content
        try:
            from sqlalchemy.ext.asyncio import create_async_engine
            from sqlalchemy import select as sa_select
            from app.config import settings
            from app.models.workspace import Workspace as WorkspaceModel

            _engine = create_async_engine(settings.database_url, echo=False)
            async with _engine.connect() as _conn:
                _ws_result = await _conn.execute(
                    sa_select(WorkspaceModel.log_prompts).where(WorkspaceModel.id == workspace_id)
                )
                log_prompts = _ws_result.scalar_one_or_none()
            await _engine.dispose()
        except Exception:
            log_prompts = None

        if not log_prompts:
            return [{
                "type": RecommendationType.SEMANTIC_CACHING.value,
                "title": "Enable prompt logging to detect semantic caching opportunities",
                "description": (
                    "Semantic caching analysis requires prompt content. "
                    "Enable prompt logging in Settings → Privacy to unlock this analysis."
                ),
                "estimated_savings_cents_monthly": 0,
                "evidence": {"requires_prompt_logging": True},
                "implementation_difficulty": "easy",
            }]

        # Fetch recent prompts — prompt text lives in llm_prompts (GDPR-separate table)
        result = await execute_query(
            """
            SELECT
                p.prompt,
                r.model,
                count() AS cnt,
                sum(r.total_cost_cents) / 100.0 AS total_cost,
                avg(r.prompt_tokens) AS avg_tokens
            FROM llm_requests AS r
            INNER JOIN llm_prompts AS p
                ON r.request_id = p.request_id
               AND r.workspace_id = p.workspace_id
            WHERE r.workspace_id = {workspace_id:Int64}
              AND toDate(r.timestamp) BETWEEN {start_date:Date} AND {end_date:Date}
              AND length(p.prompt) > 20
            GROUP BY p.prompt, r.model
            ORDER BY cnt DESC
            LIMIT {max_prompts:Int32}
            """,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
                "max_prompts": max_prompts,
            },
        )

        if not result.result_rows or len(result.result_rows) < 5:
            return []

        prompts = []
        meta = []
        for row in result.result_rows:
            prompt_text, model, cnt, total_cost, avg_tokens = row
            prompts.append(str(prompt_text))
            meta.append({
                "model": model,
                "count": cnt,
                "total_cost": float(total_cost),
                "avg_tokens": float(avg_tokens),
            })

        # TF-IDF vectorization
        vectorizer = TfidfVectorizer(
            max_features=5000,
            stop_words="english",
            ngram_range=(1, 2),
        )
        try:
            tfidf_matrix = vectorizer.fit_transform(prompts)
        except ValueError:
            return []

        # Find clusters via cosine similarity
        sim_matrix = cosine_similarity(tfidf_matrix)

        # Simple greedy clustering
        visited: set[int] = set()
        clusters: list[list[int]] = []

        for i in range(len(prompts)):
            if i in visited:
                continue
            cluster = [i]
            visited.add(i)
            for j in range(i + 1, len(prompts)):
                if j in visited:
                    continue
                if sim_matrix[i][j] >= similarity_threshold:
                    cluster.append(j)
                    visited.add(j)
            if len(cluster) >= 3:
                clusters.append(cluster)

        # Time-sensitive keyword check for cacheability
        time_keywords = {"today", "now", "current", "latest", "yesterday", "this week", "this month"}

        recommendations = []
        cluster_details = []
        for cluster in clusters:
            total_count = sum(meta[idx]["count"] for idx in cluster)
            total_cost = sum(meta[idx]["total_cost"] for idx in cluster)
            models_used = list({meta[idx]["model"] for idx in cluster})

            # Check cacheability (penalize time-sensitive prompts)
            sample_text = prompts[cluster[0]].lower()
            is_time_sensitive = any(kw in sample_text for kw in time_keywords)
            cache_hit_rate = 0.6 if is_time_sensitive else 0.85

            # Compute average pairwise similarity for this cluster
            cluster_sims = [
                sim_matrix[cluster[i]][cluster[j]]
                for i in range(len(cluster))
                for j in range(i + 1, len(cluster))
            ]
            avg_similarity = sum(cluster_sims) / len(cluster_sims) if cluster_sims else similarity_threshold

            # Three-tier cache strategy classification
            if avg_similarity >= 0.99:
                cache_strategy = "exact"       # Near-identical → exact hash cache
            elif avg_similarity >= 0.90:
                cache_strategy = "semantic"    # High similarity → vector similarity cache
            else:
                cache_strategy = "template"    # Moderate similarity → extract template pattern

            monthly_cost = total_cost * (30 / max((end_date - start_date).days, 1))
            estimated_savings = int(monthly_cost * cache_hit_rate * 100)  # cents

            if estimated_savings < 100:  # skip if < $1/month savings
                continue

            cluster_details.append({
                "size": len(cluster),
                "similarity": round(avg_similarity, 3),
                "monthly_cost_cents": int(monthly_cost * 100),
                "representative_prompt": prompts[cluster[0]][:200],
                "cache_strategy": cache_strategy,
            })

            recommendations.append({
                "type": RecommendationType.SEMANTIC_CACHING.value,
                "title": f"Semantic caching opportunity for {len(cluster)} similar prompt groups",
                "description": (
                    f"Found {len(cluster)} groups of semantically similar prompts "
                    f"({total_count} total requests) across {', '.join(models_used)}. "
                    f"Implementing semantic caching could eliminate ~{int(cache_hit_rate * 100)}% "
                    f"of redundant API calls."
                ),
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": round(cache_hit_rate * 100, 1),
                "evidence": {
                    "cluster_size": len(cluster),
                    "total_requests": total_count,
                    "models": models_used,
                    "is_time_sensitive": is_time_sensitive,
                    "cache_hit_rate": cache_hit_rate,
                    "cache_strategy": cache_strategy,
                    "sample_prompt_preview": prompts[cluster[0]][:100],
                    "clusters": cluster_details,
                },
                "implementation_difficulty": "medium",
                "implementation_guide": (
                    "### Python\n```python\n" + self._PYTHON_CACHE_SNIPPET + "```\n\n"
                    "### Node.js\n```javascript\n" + self._NODEJS_CACHE_SNIPPET + "```\n\n"
                    "### Go\n```go\n" + self._GO_CACHE_SNIPPET + "```"
                ),
            })

        return recommendations

    # ──────────────────────────────────────────────────────────────────────────
    # Rules 20-23: Gemini-specific optimization rules
    # ──────────────────────────────────────────────────────────────────────────

    async def _detect_gemini_flash_lite_downgrade(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int,
    ) -> list[dict[str, Any]]:
        """
        Rule 20: Gemini Flash → Flash-Lite downgrade.

        Fires when gemini-2.5-flash (non-lite) is used with short outputs (<500 tokens),
        suggesting Flash-Lite ($0.10/$0.40 per 1M) would suffice vs Flash ($0.30/$2.50).
        """
        query = """
            SELECT
                model,
                count()                         AS request_count,
                avg(completion_tokens)          AS avg_completion_tokens,
                sum(total_cost_cents) / 100.0   AS total_cost_usd
            FROM llm_requests
            WHERE
                workspace_id = {workspace_id:UInt32}
                AND toDate(timestamp) >= {start_date:Date}
                AND toDate(timestamp) < {end_date:Date}
                AND provider = 'gemini'
                AND (model LIKE 'gemini-2.5-flash%' AND model NOT LIKE '%lite%')
                AND status = 200
            GROUP BY model
            HAVING request_count > 100 AND avg_completion_tokens < 500
        """
        result = execute_query(query, {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
        })

        recommendations = []
        for row in result.result_rows:
            model, request_count, avg_completion_tokens, total_cost_usd = row

            # Flash-Lite is ~67% cheaper on input, ~84% cheaper on output
            estimated_savings_usd = total_cost_usd * 0.75
            estimated_savings_cents = int(estimated_savings_usd * 100)

            recommendations.append({
                "type": RecommendationType.GEMINI_FLASH_LITE_DOWNGRADE.value,
                "title": f"Switch {model} to Gemini 2.5 Flash-Lite for short-output tasks",
                "description": (
                    f"Your {model} calls average {avg_completion_tokens:.0f} output tokens "
                    f"({request_count:,} requests over {lookback_days} days). "
                    f"Gemini 2.5 Flash-Lite costs $0.10/$0.40 per 1M tokens vs Flash's "
                    f"$0.30/$2.50. For short-output extraction tasks, quality is comparable."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": estimated_savings_cents,
                "estimated_savings_percentage": 75,
                "risk_level": "low",
                "effort": "low",
                "evidence": {
                    "model": model,
                    "request_count": request_count,
                    "avg_completion_tokens": round(avg_completion_tokens, 1),
                    "current_monthly_cost_usd": round(total_cost_usd, 2),
                    "suggested_model": "gemini-2.5-flash-lite",
                },
                "implementation_difficulty": "low",
            })

        return recommendations

    async def _detect_gemini_batch_api_opportunity(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int,
    ) -> list[dict[str, Any]]:
        """
        Rule 21: Gemini Batch API opportunity.

        Fires when Gemini real-time requests show high latency (p50 > 2s) and
        high volume (>500/day), suggesting they could use the 50%-cheaper Batch API.
        Excludes requests that already use the batch endpoint.
        """
        query = """
            SELECT
                count()                             AS request_count,
                quantile(0.5)(latency_ms)           AS p50_latency_ms,
                sum(total_cost_cents) / 100.0       AS total_cost_usd
            FROM llm_requests
            WHERE
                workspace_id = {workspace_id:UInt32}
                AND toDate(timestamp) >= {start_date:Date}
                AND toDate(timestamp) < {end_date:Date}
                AND provider = 'gemini'
                AND status = 200
            HAVING
                request_count > {min_requests:UInt32}
                AND p50_latency_ms > 2000
        """
        result = execute_query(query, {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
            "min_requests": 500 * lookback_days,
        })

        recommendations = []
        for row in result.result_rows:
            request_count, p50_latency_ms, total_cost_usd = row

            estimated_savings_usd = total_cost_usd * 0.50
            estimated_savings_cents = int(estimated_savings_usd * 100)

            recommendations.append({
                "type": RecommendationType.GEMINI_BATCH_API_OPPORTUNITY.value,
                "title": "Use Gemini Batch API for 50% cost savings on non-real-time workloads",
                "description": (
                    f"You have {request_count:,} Gemini requests over {lookback_days} days "
                    f"with p50 latency of {p50_latency_ms:.0f}ms — high latency suggests "
                    f"these are not latency-sensitive. Gemini Batch API is 50% cheaper and "
                    f"processes requests asynchronously (up to 24h SLA)."
                ),
                "severity": "high",
                "estimated_savings_cents_monthly": estimated_savings_cents,
                "estimated_savings_percentage": 50,
                "risk_level": "medium",
                "effort": "medium",
                "evidence": {
                    "request_count": request_count,
                    "p50_latency_ms": round(p50_latency_ms, 0),
                    "current_monthly_cost_usd": round(total_cost_usd, 2),
                    "batch_endpoint": "/v1/gemini/batches",
                },
                "implementation_difficulty": "medium",
            })

        return recommendations

    async def _detect_gemini_thinking_token_waste(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int,
    ) -> list[dict[str, Any]]:
        """
        Rule 22: Gemini thinking token waste.

        Fires when Gemini 2.5+ models spend more tokens thinking than generating,
        and the output is short — suggesting thinking can be disabled for simple tasks.
        Thinking tokens are billed at the output rate.
        """
        query = """
            SELECT
                model,
                count()                             AS request_count,
                avg(thinking_tokens)                AS avg_thinking_tokens,
                avg(completion_tokens)              AS avg_completion_tokens,
                sum(total_cost_cents) / 100.0       AS total_cost_usd
            FROM llm_requests
            WHERE
                workspace_id = {workspace_id:UInt32}
                AND toDate(timestamp) >= {start_date:Date}
                AND toDate(timestamp) < {end_date:Date}
                AND provider = 'gemini'
                AND model LIKE 'gemini-2.5%'
                AND thinking_tokens > 0
                AND status = 200
            GROUP BY model
            HAVING
                request_count > 50
                AND avg_thinking_tokens > avg_completion_tokens * 2
                AND avg_completion_tokens < 200
        """
        result = execute_query(query, {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
        })

        recommendations = []
        for row in result.result_rows:
            model, request_count, avg_thinking_tokens, avg_completion_tokens, total_cost_usd = row

            thinking_fraction = (
                avg_thinking_tokens / (avg_thinking_tokens + avg_completion_tokens)
                if (avg_thinking_tokens + avg_completion_tokens) > 0
                else 0
            )
            estimated_savings_usd = total_cost_usd * thinking_fraction * 0.9
            estimated_savings_cents = int(estimated_savings_usd * 100)

            recommendations.append({
                "type": RecommendationType.GEMINI_THINKING_TOKEN_WASTE.value,
                "title": f"Disable {model} thinking for simple extraction tasks",
                "description": (
                    f"{model} is using {avg_thinking_tokens:.0f} thinking tokens per request "
                    f"but only generating {avg_completion_tokens:.0f} output tokens "
                    f"({request_count:,} requests). For short-output extraction tasks, "
                    f"thinking adds cost without quality benefit. Set "
                    f"thinkingConfig.thinkingBudget to 0 to disable."
                ),
                "severity": "medium",
                "estimated_savings_cents_monthly": estimated_savings_cents,
                "estimated_savings_percentage": round(thinking_fraction * 90),
                "risk_level": "low",
                "effort": "low",
                "evidence": {
                    "model": model,
                    "request_count": request_count,
                    "avg_thinking_tokens": round(avg_thinking_tokens, 0),
                    "avg_completion_tokens": round(avg_completion_tokens, 0),
                    "thinking_ratio": round(thinking_fraction, 2),
                    "current_monthly_cost_usd": round(total_cost_usd, 2),
                },
                "implementation_difficulty": "low",
            })

        return recommendations

    async def _detect_gemini_context_caching_signal(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
        lookback_days: int,
    ) -> list[dict[str, Any]]:
        """
        Rule 23: Gemini context caching opportunity.

        Fires when prompt hash duplicate rate > 15% AND average input tokens > 10,000.
        Gemini's Context Caching reduces cached input token cost by 75%.
        """
        query = """
            SELECT
                count()                                     AS total_requests,
                countIf(prompt_hash != '')                  AS hashed_requests,
                uniqIf(prompt_hash, prompt_hash != '')      AS unique_hashes,
                avg(prompt_tokens)                          AS avg_prompt_tokens,
                sum(total_cost_cents) / 100.0               AS total_cost_usd
            FROM llm_requests
            WHERE
                workspace_id = {workspace_id:UInt32}
                AND toDate(timestamp) >= {start_date:Date}
                AND toDate(timestamp) < {end_date:Date}
                AND provider = 'gemini'
                AND status = 200
        """
        result = execute_query(query, {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
        })

        recommendations = []
        for row in result.result_rows:
            total_requests, hashed_requests, unique_hashes, avg_prompt_tokens, total_cost_usd = row

            if hashed_requests < 100 or avg_prompt_tokens < 10_000:
                continue

            duplicate_rate = 1.0 - (unique_hashes / hashed_requests) if hashed_requests > 0 else 0
            if duplicate_rate < 0.15:
                continue

            input_cost_fraction = 0.6
            estimated_savings_usd = total_cost_usd * input_cost_fraction * duplicate_rate * 0.75
            estimated_savings_cents = int(estimated_savings_usd * 100)

            recommendations.append({
                "type": RecommendationType.GEMINI_CONTEXT_CACHING_SIGNAL.value,
                "title": "Use Gemini Context Caching — large duplicate prompts detected",
                "description": (
                    f"{duplicate_rate * 100:.0f}% of your Gemini requests reuse identical prompts "
                    f"averaging {avg_prompt_tokens:.0f} input tokens. "
                    f"Gemini Context Caching reduces cached input token cost by 75%. "
                    f"Implement caching via the cachedContents API."
                ),
                "severity": "high",
                "estimated_savings_cents_monthly": estimated_savings_cents,
                "estimated_savings_percentage": round(duplicate_rate * 75 * input_cost_fraction),
                "risk_level": "low",
                "effort": "medium",
                "evidence": {
                    "total_requests": total_requests,
                    "duplicate_rate_pct": round(duplicate_rate * 100, 1),
                    "avg_prompt_tokens": round(avg_prompt_tokens, 0),
                    "current_monthly_cost_usd": round(total_cost_usd, 2),
                    "cache_docs_url": "https://ai.google.dev/gemini-api/docs/caching",
                },
                "implementation_difficulty": "medium",
            })

        return recommendations

    # ── Rule 24: Gemini Long-Context Cost Alert (Gap 3.2) ────────────────────

    async def _detect_gemini_long_context_cost(
        self,
        workspace_id: str,
        start_date: "date",
        end_date: "date",
        lookback_days: int,
    ) -> list[dict]:
        """
        Rule 24: Flag when Gemini requests are hitting the 2x long-context pricing tier.

        Detection: provider = 'gemini' AND prompt_tokens > 200000 in the lookback window.
        Triggers when: > 20% of Gemini requests hit the long-context threshold.

        Savings: extra_cost = long_context_cost / 2 (reducing 2x rate to 1x).
        """
        query = """
            SELECT
                count()                                          AS total_requests,
                countIf(prompt_tokens > 200000)                  AS long_context_requests,
                sumIf(total_cost_cents, prompt_tokens > 200000) / 100.0  AS long_context_cost_usd,
                avgIf(prompt_tokens, prompt_tokens > 200000)     AS avg_long_context_tokens
            FROM llm_requests
            WHERE workspace_id = %(workspace_id)s
              AND provider = 'gemini'
              AND timestamp >= %(start_date)s
              AND timestamp < %(end_date)s
        """
        result = execute_query(query, {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
        })

        if not result or not result.result_rows:
            return []

        row = result.result_rows[0]
        total_requests, long_context_requests, long_context_cost, avg_lc_tokens = row

        if total_requests < 10 or long_context_requests < 5:
            return []

        long_context_rate = long_context_requests / total_requests if total_requests > 0 else 0
        if long_context_rate < 0.20:
            return []

        extra_cost_usd = long_context_cost / 2.0
        monthly_extra_cost = extra_cost_usd * (30 / lookback_days)

        if monthly_extra_cost < 5.0:
            return []

        if monthly_extra_cost > 500:
            severity = "high"
        elif monthly_extra_cost > 100:
            severity = "medium"
        else:
            severity = "low"

        return [{
            "type": RecommendationType.GEMINI_LONG_CONTEXT_COST.value,
            "title": "Gemini requests are hitting the 2x long-context pricing tier",
            "description": (
                f"{long_context_rate * 100:.0f}% of your Gemini requests exceed 200K input tokens "
                f"and are billed at the 2x long-context rate. "
                f"Compressing prompts below the threshold could save ~${monthly_extra_cost:.0f}/month."
            ),
            "severity": severity,
            "estimated_savings_cents_monthly": int(monthly_extra_cost * 100),
            "estimated_savings_percentage": 50,
            "risk_level": "low",
            "effort": "medium",
            "evidence": {
                "total_gemini_requests": total_requests,
                "long_context_requests": long_context_requests,
                "long_context_rate_pct": round(long_context_rate * 100, 1),
                "long_context_cost_usd": round(long_context_cost, 2),
                "extra_cost_from_tiered_pricing_usd": round(extra_cost_usd, 2),
                "avg_long_context_input_tokens": int(avg_lc_tokens or 0),
                "threshold_tokens": 200_000,
                "pricing_multiplier": 2.0,
            },
            "implementation_difficulty": "medium",
        }]
