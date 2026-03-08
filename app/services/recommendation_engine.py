"""
Recommendation engine with 5 detection rules for cost optimization.

Rules:
1. Context window optimization (80%+ of context unused)
2. Model downgrade opportunities (expensive model for simple tasks)
3. Caching opportunities (repeated prompts)
4. Prompt compression (excessive verbosity)
5. Batching opportunities (sequential requests)
"""

from datetime import date, datetime, timedelta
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
        # Matches large-context expensive models across OpenAI, Anthropic, LLaMA, and Mistral.
        # Uses startsWith() to handle versioned model IDs (e.g. claude-sonnet-4-5-20250929).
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
          AND (
              -- OpenAI
              startsWith(model, 'gpt-4-turbo')
              OR startsWith(model, 'gpt-4o')
              OR startsWith(model, 'gpt-4')
              -- Anthropic (legacy + current)
              OR startsWith(model, 'claude-3-opus')
              OR startsWith(model, 'claude-3-sonnet')
              OR startsWith(model, 'claude-opus-4')
              OR startsWith(model, 'claude-sonnet-4-5')
              -- Meta LLaMA (large context variants)
              OR startsWith(model, 'llama-3.1-405b')
              OR startsWith(model, 'llama-3.1-70b')
              OR startsWith(model, 'llama-3.3-70b')
              OR startsWith(model, 'llama-3.2-90b')
              OR startsWith(model, 'meta-llama-3.1-405b')
              OR startsWith(model, 'meta-llama-3.1-70b')
              OR startsWith(model, 'meta-llama-3.3-70b')
              -- Mistral (large context variants)
              OR startsWith(model, 'mistral-large')
              OR startsWith(model, 'mixtral-8x22b')
          )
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
        # Uses startsWith() to handle versioned model IDs (e.g. claude-sonnet-4-5-20250929).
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
          AND (
              -- OpenAI
              startsWith(model, 'gpt-4o')
              OR startsWith(model, 'gpt-4-turbo')
              OR startsWith(model, 'gpt-4')
              -- Anthropic (legacy + current)
              OR startsWith(model, 'claude-3-opus')
              OR startsWith(model, 'claude-3-sonnet')
              OR startsWith(model, 'claude-opus-4')
              OR startsWith(model, 'claude-sonnet-4-5')
              -- Meta LLaMA (expensive tiers)
              OR startsWith(model, 'llama-3.1-405b')
              OR startsWith(model, 'llama-3.1-70b')
              OR startsWith(model, 'llama-3.3-70b')
              OR startsWith(model, 'llama-3.2-90b')
              OR startsWith(model, 'meta-llama-3.1-405b')
              OR startsWith(model, 'meta-llama-3.1-70b')
              OR startsWith(model, 'meta-llama-3.3-70b')
              -- Mistral (expensive tiers)
              OR startsWith(model, 'mistral-large')
              OR startsWith(model, 'mixtral-8x22b')
              OR startsWith(model, 'mixtral-8x7b')
          )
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

        # Prefix-keyed downgrade map — matched via startsWith so versioned IDs resolve correctly.
        # Format: "model_prefix": ("suggested_model", savings_pct)
        downgrade_map = {
            # OpenAI
            "gpt-4o-mini": ("gpt-4o-mini", 0),       # already the mini tier, skip
            "gpt-4o": ("gpt-4o-mini", 75),
            "gpt-4-turbo": ("gpt-4o-mini", 70),
            "gpt-4": ("gpt-4o-mini", 75),
            # Anthropic legacy
            "claude-3-opus": ("claude-3-sonnet", 80),
            "claude-3-sonnet": ("claude-3-haiku", 75),
            # Anthropic current (4.x family)
            "claude-opus-4": ("claude-sonnet-4-5", 80),
            "claude-sonnet-4-5": ("claude-haiku-4-5", 73),
            # Meta LLaMA — prefer smaller model in same generation
            "llama-3.1-405b": ("llama-3.1-70b", 70),
            "meta-llama-3.1-405b": ("meta-llama-3.1-70b", 70),
            "llama-3.1-70b": ("llama-3.1-8b", 60),
            "meta-llama-3.1-70b": ("meta-llama-3.1-8b", 60),
            "llama-3.3-70b": ("llama-3.1-8b", 55),
            "meta-llama-3.3-70b": ("meta-llama-3.1-8b", 55),
            "llama-3.2-90b": ("llama-3.2-11b", 60),
            # Mistral
            "mistral-large": ("mistral-small", 75),
            "mixtral-8x22b": ("mixtral-8x7b", 60),
            "mixtral-8x7b": ("mistral-7b", 50),
        }

        def find_downgrade(model_name: str) -> tuple[str, int] | None:
            """Prefix-match model_name against downgrade_map keys (longest prefix wins)."""
            matches = [k for k in downgrade_map if model_name.startswith(k)]
            if not matches:
                return None
            best = max(matches, key=len)
            suggested, pct = downgrade_map[best]
            # Skip entries that are already the cheap tier (savings = 0)
            if pct == 0:
                return None
            return suggested, pct

        for row in result.result_rows:
            model = row[0]
            request_count = row[1]
            avg_completion = row[2]
            total_cost = row[3]

            match = find_downgrade(model)
            if match:
                suggested_model, savings_pct = match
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

    async def detect_semantic_clustering(
        self,
        workspace_id: int,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """
        Rule 6: Detect semantic prompt clusters using TF-IDF cosine similarity.

        Triggers when: Similar (but not identical) prompts are repeated.
        This finds groups of prompts that could share cached responses.

        Upgrade path: Replace TfidfVectorizer with sentence-transformers for higher accuracy.
        """
        # Query recent prompts from llm_prompts table (if logging enabled)
        query = """
        SELECT
            request_id,
            prompt,
            workspace_id
        FROM llm_prompts
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        LIMIT 5000
        """

        try:
            result = execute_query(
                query,
                {
                    "workspace_id": workspace_id,
                    "start_date": start_date,
                    "end_date": end_date,
                },
            )
        except Exception:
            return []  # llm_prompts may not be populated if logging disabled

        if result.row_count < 10:
            return []

        prompts = [
            {"request_id": row[0], "prompt_content": row[1]}
            for row in result.result_rows
            if row[1] and len(row[1]) > 20  # skip very short prompts
        ]

        if len(prompts) < 10:
            return []

        clusters = self._tfidf_cluster(prompts, threshold=0.85, min_cluster_size=5)

        if not clusters:
            return []

        # Calculate total cost for clustered prompts
        total_clustered = sum(len(c) for c in clusters)
        # Estimate 70% cache hit rate for semantically similar prompts
        # Use average cost from llm_requests as proxy
        cost_query = """
        SELECT avg(total_cost_cents) as avg_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND date >= {start_date:Date}
          AND date <= {end_date:Date}
        """
        cost_result = execute_query(cost_query, {
            "workspace_id": workspace_id,
            "start_date": start_date,
            "end_date": end_date,
        })

        avg_cost_cents = 1.0  # default $0.01
        if cost_result.row_count > 0 and cost_result.first_row[0]:
            avg_cost_cents = float(cost_result.first_row[0])

        estimated_savings_cents = int(total_clustered * avg_cost_cents * 0.7)

        return [{
            "type": RecommendationType.SEMANTIC_CACHING.value,
            "title": f"Semantic caching opportunity: {len(clusters)} prompt clusters detected",
            "description": (
                f"We detected {len(clusters)} clusters of semantically similar prompts "
                f"({total_clustered} total prompts) using TF-IDF analysis. "
                f"Implementing semantic caching could save up to 70% on these requests "
                f"by serving cached responses for highly similar queries."
            ),
            "estimated_savings_cents_monthly": estimated_savings_cents,
            "estimated_savings_percentage": 25.0,
            "evidence": {
                "cluster_count": len(clusters),
                "total_clustered_prompts": total_clustered,
                "avg_cluster_size": round(total_clustered / len(clusters), 1),
                "similarity_threshold": 0.85,
                "method": "tfidf_cosine_similarity",
            },
            "implementation_difficulty": "hard",
        }]

    def _tfidf_cluster(
        self,
        prompts: list[dict],
        threshold: float = 0.85,
        min_cluster_size: int = 5,
    ) -> list[list[dict]]:
        """
        Cluster prompts using TF-IDF cosine similarity.

        Uses scikit-learn (no API cost). Upgrade path: replace vectorizer
        with sentence_transformers.SentenceTransformer for semantic embeddings.
        """
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.metrics.pairwise import cosine_similarity
            import numpy as np
        except ImportError:
            return []  # scikit-learn not installed

        texts = [p["prompt_content"] for p in prompts]

        vectorizer = TfidfVectorizer(
            max_features=5000,
            stop_words="english",
            ngram_range=(1, 2),
            min_df=2,
        )

        try:
            tfidf_matrix = vectorizer.fit_transform(texts)
        except ValueError:
            return []  # not enough unique terms

        # Compute cosine similarity matrix
        sim_matrix = cosine_similarity(tfidf_matrix)

        # Greedy clustering
        n = len(prompts)
        assigned = [False] * n
        clusters = []

        for i in range(n):
            if assigned[i]:
                continue
            cluster = [i]
            assigned[i] = True
            for j in range(i + 1, n):
                if not assigned[j] and sim_matrix[i, j] >= threshold:
                    cluster.append(j)
                    assigned[j] = True
            if len(cluster) >= min_cluster_size:
                clusters.append([prompts[k] for k in cluster])

        return clusters

    def _assess_cacheability(self, prompt: str) -> tuple[str, str]:
        """
        Assess whether a prompt is likely to be cacheable.

        Returns (level, reason): level is "high" or "low".
        """
        TIME_SENSITIVE_KEYWORDS = [
            "today", "yesterday", "current", "latest", "recent", "now",
            "this week", "this month", "right now", "at the moment",
            "currently", "as of", "last updated",
        ]
        for kw in TIME_SENSITIVE_KEYWORDS:
            if kw in prompt.lower():
                return ("low", f"Contains time-sensitive keyword: '{kw}'")
        return ("high", "No time-sensitive content detected")
