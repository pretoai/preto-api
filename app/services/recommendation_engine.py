"""
Recommendation engine with 5 detection rules for cost optimization.

Rules:
1. Model downgrade (expensive model for simple tasks — read from pricing.yaml)
2. Duplicate caching (repeated identical prompts)
3. Cheaper embeddings (legacy embedding models in use)
4. Prompt optimization (large prompts, small outputs on expensive models)
5. Rate limit waste (frequent 429 errors)
"""

from datetime import date, datetime, timedelta
from typing import Any

from app.core.clickhouse import execute_query
from app.core.constants import RecommendationType
from app.core.pricing_config import get_downgrade_paths, get_embedding_downgrades, get_expensive_models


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
          AND date >= {{start_date:Date}}
          AND date <= {{end_date:Date}}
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
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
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
          AND date >= {{start_date:Date}}
          AND date <= {{end_date:Date}}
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
            avg(input_tokens) as avg_input_tokens,
            avg(output_tokens) as avg_output_tokens,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND date >= {{start_date:Date}}
          AND date <= {{end_date:Date}}
          AND input_tokens > 2000
          AND output_tokens < 500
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
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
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
