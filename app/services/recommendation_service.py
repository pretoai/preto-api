"""Recommendation service for CRUD and status transitions."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import RecommendationStatus, RecommendationType
from app.repositories.recommendation_repo import RecommendationRepository
from app.services.recommendation_engine import RecommendationEngine


class RecommendationService:
    """Service for recommendation operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.recommendation_repo = RecommendationRepository(db)
        self.engine = RecommendationEngine()

    async def generate_recommendations_for_workspace(
        self,
        workspace_id: int,
        lookback_days: int = 30,
    ) -> list[int]:
        """
        Generate recommendations for workspace.

        Deletes existing active recommendations and creates new ones.

        Args:
            workspace_id: Workspace ID
            lookback_days: Days to analyze (default: 30)

        Returns:
            List of created recommendation IDs
        """
        # Delete existing active recommendations
        await self.recommendation_repo.delete_workspace_recommendations(
            workspace_id,
            status=RecommendationStatus.ACTIVE.value,
        )

        # Generate new recommendations
        recommendations = await self.engine.generate_recommendations(
            workspace_id,
            lookback_days,
        )

        # Create recommendation records
        created_ids = []
        for rec_data in recommendations:
            # Add implementation guide
            rec_data["implementation_guide"] = self._generate_implementation_guide(
                rec_data["type"]
            )

            # Set expiry (30 days from now)
            rec_data["expires_at"] = datetime.now(UTC) + timedelta(days=30)
            rec_data["workspace_id"] = workspace_id

            recommendation = await self.recommendation_repo.create(**rec_data)
            created_ids.append(recommendation.id)

        await self.db.commit()

        return created_ids

    async def get_recommendations(
        self,
        workspace_id: int,
        status: str | None = None,
    ) -> list[dict]:
        """Get recommendations for workspace."""
        recommendations = await self.recommendation_repo.get_workspace_recommendations(
            workspace_id,
            status,
        )

        return [
            {
                "id": rec.id,
                "type": rec.type,
                "title": rec.title,
                "description": rec.description,
                "estimated_savings_cents_monthly": rec.estimated_savings_cents_monthly,
                "estimated_savings_percentage": rec.estimated_savings_percentage,
                "evidence": rec.evidence,
                "implementation_guide": rec.implementation_guide,
                "implementation_difficulty": rec.implementation_difficulty,
                "status": rec.status,
                "implemented_at": rec.implemented_at.isoformat() if rec.implemented_at else None,
                "actual_savings_cents_monthly": rec.actual_savings_cents_monthly,
                "created_at": rec.created_at.isoformat(),
                "expires_at": rec.expires_at.isoformat() if rec.expires_at else None,
            }
            for rec in recommendations
        ]

    async def implement_recommendation(
        self,
        recommendation_id: int,
        user_id: int,
    ) -> dict:
        """Mark recommendation as implemented."""
        recommendation = await self.recommendation_repo.get_by_id(recommendation_id)

        if not recommendation:
            raise ValueError("Recommendation not found")

        if recommendation.status != RecommendationStatus.ACTIVE.value:
            raise ValueError("Only active recommendations can be implemented")

        recommendation = await self.recommendation_repo.mark_as_implemented(
            recommendation,
            user_id,
        )

        await self.db.commit()

        return {
            "id": recommendation.id,
            "status": recommendation.status,
            "implemented_at": recommendation.implemented_at.isoformat(),
        }

    async def dismiss_recommendation(
        self,
        recommendation_id: int,
        user_id: int,
        reason: str | None = None,
    ) -> dict:
        """Dismiss recommendation."""
        recommendation = await self.recommendation_repo.get_by_id(recommendation_id)

        if not recommendation:
            raise ValueError("Recommendation not found")

        if recommendation.status != RecommendationStatus.ACTIVE.value:
            raise ValueError("Only active recommendations can be dismissed")

        recommendation = await self.recommendation_repo.mark_as_dismissed(
            recommendation,
            user_id,
            reason,
        )

        await self.db.commit()

        return {
            "id": recommendation.id,
            "status": recommendation.status,
            "dismissed_at": recommendation.dismissed_at.isoformat(),
        }

    async def update_savings(
        self,
        recommendation_id: int,
        actual_savings_cents_monthly: int,
    ) -> dict:
        """Update actual savings for implemented recommendation."""
        recommendation = await self.recommendation_repo.get_by_id(recommendation_id)

        if not recommendation:
            raise ValueError("Recommendation not found")

        if recommendation.status != RecommendationStatus.IMPLEMENTED.value:
            raise ValueError("Can only update savings for implemented recommendations")

        recommendation = await self.recommendation_repo.update_savings(
            recommendation,
            actual_savings_cents_monthly,
        )

        await self.db.commit()

        return {
            "id": recommendation.id,
            "estimated_savings_cents_monthly": recommendation.estimated_savings_cents_monthly,
            "actual_savings_cents_monthly": recommendation.actual_savings_cents_monthly,
            "savings_accuracy_percent": round(
                (actual_savings_cents_monthly / recommendation.estimated_savings_cents_monthly) * 100,
                2,
            )
            if recommendation.estimated_savings_cents_monthly > 0
            else 0,
        }

    def _generate_implementation_guide(self, recommendation_type: str) -> str:
        """Generate implementation guide for recommendation type."""
        guides = {
            RecommendationType.MODEL_DOWNGRADE.value: """
# Implementation Guide: Model Downgrade

## Python
```python
# Route requests to cheaper model based on task complexity
def get_model_for_task(task_complexity: str) -> str:
    if task_complexity == "simple":
        return "gpt-5-mini"   # 80% cheaper than gpt-5
    return "gpt-5"

response = openai.chat.completions.create(
    model=get_model_for_task("simple"),
    messages=[{"role": "user", "content": prompt}],
)
```

## Node.js
```javascript
function getModelForTask(taskComplexity) {
  return taskComplexity === 'simple' ? 'gpt-5-mini' : 'gpt-5';
}

const response = await openai.chat.completions.create({
  model: getModelForTask('simple'),
  messages: [{ role: 'user', content: prompt }],
});
```

## Go
```go
func getModelForTask(complexity string) string {
    if complexity == "simple" {
        return "gpt-5-mini"
    }
    return "gpt-5"
}
```
""",
            RecommendationType.DUPLICATE_CACHING.value: """
# Implementation Guide: Duplicate Prompt Caching

## Python (with Redis)
```python
import hashlib
import json
import redis

cache = redis.Redis(host='localhost', port=6379)

def cached_completion(prompt: str, model: str = "gpt-5"):
    key = f"llm:{hashlib.sha256(prompt.encode()).hexdigest()}"

    cached = cache.get(key)
    if cached:
        return json.loads(cached)

    response = openai.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
    )
    result = response.choices[0].message.content

    # 24-hour TTL — adjust for your use case
    cache.setex(key, 86400, json.dumps(result))
    return result
```

## Node.js (with Redis)
```javascript
import Redis from 'ioredis';
import crypto from 'crypto';

const redis = new Redis();

async function cachedCompletion(prompt, model = 'gpt-5') {
  const key = `llm:${crypto.createHash('sha256').update(prompt).digest('hex')}`;

  const cached = await redis.get(key);
  if (cached) return JSON.parse(cached);

  const response = await openai.chat.completions.create({
    model, messages: [{ role: 'user', content: prompt }],
  });
  const result = response.choices[0].message.content;

  await redis.setex(key, 86400, JSON.stringify(result));
  return result;
}
```
""",
            RecommendationType.RATE_LIMIT_WASTE.value: """
# Implementation Guide: Rate Limit Backoff & Request Queuing

## Python (exponential backoff with jitter)
```python
import asyncio
import random
from openai import RateLimitError

async def completion_with_backoff(prompt: str, max_retries: int = 5):
    for attempt in range(max_retries):
        try:
            return await openai.chat.completions.create(
                model="gpt-5",
                messages=[{"role": "user", "content": prompt}],
            )
        except RateLimitError:
            if attempt == max_retries - 1:
                raise
            wait = (2 ** attempt) + random.uniform(0, 1)
            await asyncio.sleep(wait)
```

## Node.js
```javascript
async function completionWithBackoff(prompt, maxRetries = 5) {
  for (let attempt = 0; attempt < maxRetries; attempt++) {
    try {
      return await openai.chat.completions.create({
        model: 'gpt-5',
        messages: [{ role: 'user', content: prompt }],
      });
    } catch (err) {
      if (err.status !== 429 || attempt === maxRetries - 1) throw err;
      const wait = (2 ** attempt + Math.random()) * 1000;
      await new Promise(r => setTimeout(r, wait));
    }
  }
}
```

## Request Queuing (Python)
```python
import asyncio

_semaphore = asyncio.Semaphore(10)  # max 10 concurrent requests

async def rate_limited_completion(prompt: str):
    async with _semaphore:
        return await openai.chat.completions.create(
            model="gpt-5",
            messages=[{"role": "user", "content": prompt}],
        )
```
""",
            RecommendationType.CHEAPER_EMBEDDINGS.value: """
# Implementation Guide: Switch Embedding Model

## Python
```python
# Before (expensive / legacy)
response = openai.embeddings.create(
    model="text-embedding-ada-002",  # or text-embedding-3-large
    input=text,
)

# After (cheaper, equal or better quality)
response = openai.embeddings.create(
    model="text-embedding-3-small",  # 85% cheaper
    input=text,
)

embedding = response.data[0].embedding
```

## Node.js
```javascript
// Before
const response = await openai.embeddings.create({
  model: 'text-embedding-ada-002',
  input: text,
});

// After
const response = await openai.embeddings.create({
  model: 'text-embedding-3-small',  // 85% cheaper
  input: text,
});

const embedding = response.data[0].embedding;
```

**Note:** Existing embeddings in your vector store must be re-generated with the new
model before switching, as embeddings from different models are not compatible.
""",
            RecommendationType.PROMPT_OPTIMIZATION.value: """
# Implementation Guide: Prompt Optimization

## Techniques

### 1. Remove redundant examples
```python
# Before (verbose)
prompt = (
    "Examples:\n"
    "1. Input: 'Hello world', Output: 'HELLO WORLD'\n"
    "2. Input: 'foo bar', Output: 'FOO BAR'\n"
    "3. Input: 'test case', Output: 'TEST CASE'\n"
    "Convert the following to uppercase: {text}"
)

# After (concise)
prompt = "Uppercase: {text}"
```

### 2. Use structured formats instead of natural language instructions
```python
# Before
prompt = "Please analyze the sentiment of the following text and tell me..."

# After
prompt = '{"task": "sentiment", "output": "positive|negative|neutral", "input": "..."}'
```

### 3. Trim system prompts
```python
# Audit your system prompt token count
import tiktoken
enc = tiktoken.get_encoding("cl100k_base")
tokens = enc.encode(system_prompt)
print(f"System prompt: {len(tokens)} tokens")
# Target: under 500 tokens for most use cases
```

### 4. Use few-shot sparingly
```python
# One well-chosen example is usually enough
# More examples → marginally better accuracy, but linear cost increase
```
""",
        }

        return guides.get(recommendation_type, "Implementation guide not available.")
