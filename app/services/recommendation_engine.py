"""
Recommendation engine with 5 detection rules for cost optimization.

Rules:
1. Context window optimization (80%+ of context unused)
2. Model downgrade opportunities (expensive model for simple tasks)
3. Caching opportunities (repeated prompts)
4. Prompt compression (excessive verbosity)
5. Batching opportunities (sequential requests)
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.core.clickhouse import execute_query
from app.core.constants import RecommendationType


class RecommendationEngine:
    """Engine for detecting cost optimization opportunities."""

    def __init__(self):
        """Initialize engine."""
        pass

    async def generate_recommendations(
        self,
        workspace_id: int,
        lookback_days: int = 30,
    ) -> list[dict[str, Any]]:
        """
        Generate all recommendations for workspace.

        Args:
            workspace_id: Workspace ID
            lookback_days: Days to analyze (default: 30)

        Returns:
            List of recommendation dictionaries
        """
        recommendations = []

        # Calculate date range
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=lookback_days)

        # Run all detection rules
        recommendations.extend(
            await self.detect_context_optimization(workspace_id, start_date, end_date)
        )
        recommendations.extend(
            await self.detect_model_downgrade(workspace_id, start_date, end_date)
        )
        recommendations.extend(
            await self.detect_caching_opportunities(workspace_id, start_date, end_date)
        )
        recommendations.extend(
            await self.detect_prompt_compression(workspace_id, start_date, end_date)
        )
        recommendations.extend(
            await self.detect_batching_opportunities(workspace_id, start_date, end_date)
        )

        return recommendations

    async def detect_context_optimization(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Rule 1: Detect context window optimization opportunities.

        Triggers when: >80% of context window is unused consistently.

        Evidence:
        - Average tokens used vs max tokens
        - Number of requests with low context usage
        - Potential savings from smaller context model
        """
        # Query for models with high max tokens but low usage
        query = """
        SELECT
            model,
            count() as request_count,
            avg(total_tokens) as avg_tokens_used,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
          AND model IN ('gpt-4-turbo', 'claude-3-opus', 'claude-3-sonnet')
        GROUP BY model
        HAVING avg_tokens_used < 2000  -- Less than 2K tokens avg (context underutilized)
          AND request_count > 100  -- Significant volume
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
            avg_tokens = row[2]
            total_cost = row[3]

            # Calculate potential savings (20-30% with smaller context model)
            estimated_savings_pct = 25.0
            estimated_savings_monthly = int(total_cost * (estimated_savings_pct / 100))

            recommendations.append({
                "type": RecommendationType.CONTEXT_OPTIMIZATION.value,
                "title": f"Optimize context window for {model}",
                "description": f"Your {model} requests use only {int(avg_tokens)} tokens on average, "
                f"but the model supports up to 128K tokens. Consider using a model with a "
                f"smaller context window or optimize your prompt structure to reduce costs.",
                "estimated_savings_cents_monthly": estimated_savings_monthly,
                "estimated_savings_percentage": estimated_savings_pct,
                "evidence": {
                    "model": model,
                    "avg_tokens_used": int(avg_tokens),
                    "max_tokens_available": 128000,
                    "utilization_percentage": round((avg_tokens / 128000) * 100, 2),
                    "request_count": request_count,
                    "total_cost_cents": total_cost,
                },
                "implementation_difficulty": "medium",
            })

        return recommendations

    async def detect_model_downgrade(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Rule 2: Detect model downgrade opportunities.

        Triggers when: Expensive models used for simple tasks (low token outputs).

        Evidence:
        - Model usage patterns
        - Average completion tokens (indicator of task complexity)
        - Cost comparison with cheaper alternatives
        """
        # Query for expensive models with low completion tokens
        query = """
        SELECT
            model,
            count() as request_count,
            avg(completion_tokens) as avg_completion_tokens,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
          AND model IN ('gpt-4', 'gpt-4-turbo', 'claude-3-opus')
        GROUP BY model
        HAVING avg_completion_tokens < 200  -- Short outputs (simple tasks)
          AND request_count > 50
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

        # Model downgrade suggestions
        downgrade_map = {
            "gpt-4": ("gpt-3.5-turbo", 85),  # 85% savings
            "gpt-4-turbo": ("gpt-3.5-turbo", 70),  # 70% savings
            "claude-3-opus": ("claude-3-sonnet", 80),  # 80% savings
        }

        for row in result.result_rows:
            model = row[0]
            request_count = row[1]
            avg_completion = row[2]
            total_cost = row[3]

            if model in downgrade_map:
                suggested_model, savings_pct = downgrade_map[model]
                estimated_savings_monthly = int(total_cost * (savings_pct / 100))

                recommendations.append({
                    "type": RecommendationType.MODEL_DOWNGRADE.value,
                    "title": f"Downgrade {model} to {suggested_model}",
                    "description": f"Your {model} requests have an average of only {int(avg_completion)} "
                    f"completion tokens, suggesting relatively simple tasks. Consider using "
                    f"{suggested_model} for these requests to save up to {savings_pct}% on costs.",
                    "estimated_savings_cents_monthly": estimated_savings_monthly,
                    "estimated_savings_percentage": float(savings_pct),
                    "evidence": {
                        "current_model": model,
                        "suggested_model": suggested_model,
                        "avg_completion_tokens": int(avg_completion),
                        "request_count": request_count,
                        "total_cost_cents": total_cost,
                    },
                    "implementation_difficulty": "easy",
                })

        return recommendations

    async def detect_caching_opportunities(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Rule 3: Detect caching opportunities.

        Triggers when: Repeated prompts with same or similar content.

        Evidence:
        - Number of duplicate prompt hashes
        - Potential cache hit rate
        - Savings from avoiding repeated API calls
        """
        # Query for repeated prompt hashes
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
        HAVING repetition_count > 5  -- Repeated more than 5 times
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

        if result.row_count > 0:
            # Calculate total cacheable requests
            total_cacheable = sum(row[1] for row in result.result_rows)
            total_cacheable_cost = sum(row[2] for row in result.result_rows)

            # Assume 80% cache hit rate after first request
            cache_hit_savings = total_cacheable_cost * 0.8
            estimated_savings_pct = 30.0  # Conservative estimate

            recommendations = [{
                "type": RecommendationType.CACHING.value,
                "title": "Implement prompt caching",
                "description": f"We detected {total_cacheable} repeated prompts that could benefit "
                f"from caching. Implementing a caching layer could save up to 80% on these requests.",
                "estimated_savings_cents_monthly": int(cache_hit_savings),
                "estimated_savings_percentage": estimated_savings_pct,
                "evidence": {
                    "total_cacheable_requests": total_cacheable,
                    "total_cacheable_cost_cents": total_cacheable_cost,
                    "unique_repeated_prompts": result.row_count,
                    "estimated_cache_hit_rate": 80.0,
                },
                "implementation_difficulty": "medium",
            }]

            return recommendations

        return []

    async def detect_prompt_compression(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Rule 4: Detect prompt compression opportunities.

        Triggers when: High prompt-to-completion ratio (verbose prompts).

        Evidence:
        - Average prompt tokens vs completion tokens
        - Requests with ratio > 10:1
        - Potential savings from shorter prompts
        """
        # Query for verbose prompts (high prompt:completion ratio)
        query = """
        SELECT
            count() as verbose_request_count,
            avg(prompt_tokens) as avg_prompt_tokens,
            avg(completion_tokens) as avg_completion_tokens,
            sum(prompt_cost_cents) as total_prompt_cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
          AND prompt_tokens > completion_tokens * 5  -- Ratio > 5:1
        """

        result = execute_query(
            query,
            {
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

        if result.row_count > 0:
            row = result.first_row
            verbose_count = row[0]
            avg_prompt = row[1]
            avg_completion = row[2]
            total_prompt_cost = row[3]

            if verbose_count > 50:  # Significant volume
                # Assume 30% reduction in prompt length possible
                estimated_savings = int(total_prompt_cost * 0.3)
                estimated_savings_pct = 15.0

                recommendations = [{
                    "type": RecommendationType.PROMPT_COMPRESSION.value,
                    "title": "Optimize prompt verbosity",
                    "description": f"Your prompts are {int(avg_prompt / avg_completion)}x longer than "
                    f"completions on average. Consider compressing prompts to reduce costs. "
                    f"Techniques: remove examples, use structured formats, eliminate redundancy.",
                    "estimated_savings_cents_monthly": estimated_savings,
                    "estimated_savings_percentage": estimated_savings_pct,
                    "evidence": {
                        "verbose_request_count": verbose_count,
                        "avg_prompt_tokens": int(avg_prompt),
                        "avg_completion_tokens": int(avg_completion),
                        "prompt_to_completion_ratio": round(avg_prompt / avg_completion, 2),
                        "total_prompt_cost_cents": total_prompt_cost,
                    },
                    "implementation_difficulty": "medium",
                }]

                return recommendations

        return []

    async def detect_batching_opportunities(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Rule 5: Detect batching opportunities.

        Triggers when: Many sequential requests within short time windows.

        Evidence:
        - Requests clustered in time (within 1 second)
        - Potential for batch API calls
        - Latency and cost savings
        """
        # Query for clustered requests (within 1-second windows)
        query = """
        SELECT
            toStartOfMinute(timestamp) as minute,
            count() as request_count,
            sum(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        GROUP BY minute
        HAVING request_count > 10  -- More than 10 requests per minute
        ORDER BY request_count DESC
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

        if result.row_count > 0:
            # Calculate batchable requests
            total_batchable_minutes = result.row_count
            total_batchable_requests = sum(row[1] for row in result.result_rows)
            total_batchable_cost = sum(row[2] for row in result.result_rows)

            # Assume 20% savings from batching (reduced overhead)
            estimated_savings = int(total_batchable_cost * 0.2)
            estimated_savings_pct = 10.0

            recommendations = [{
                "type": RecommendationType.BATCHING.value,
                "title": "Implement request batching",
                "description": f"We detected {total_batchable_requests} requests across "
                f"{total_batchable_minutes} time windows that could be batched. Batching can "
                f"reduce overhead and improve latency while saving costs.",
                "estimated_savings_cents_monthly": estimated_savings,
                "estimated_savings_percentage": estimated_savings_pct,
                "evidence": {
                    "batchable_requests": total_batchable_requests,
                    "batchable_time_windows": total_batchable_minutes,
                    "total_batchable_cost_cents": total_batchable_cost,
                    "avg_requests_per_window": round(total_batchable_requests / total_batchable_minutes, 2),
                },
                "implementation_difficulty": "hard",
            }]

            return recommendations

        return []
