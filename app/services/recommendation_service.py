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
            RecommendationType.CONTEXT_OPTIMIZATION.value: """
# Implementation Guide: Context Window Optimization

## Python
```python
# Use a smaller context window model
import openai

response = openai.ChatCompletion.create(
    model="gpt-3.5-turbo",  # Instead of gpt-4-turbo
    messages=[{"role": "user", "content": prompt}],
    max_tokens=2000  # Limit context explicitly
)
```

## Node.js
```javascript
const response = await openai.createChatCompletion({
  model: 'gpt-3.5-turbo',
  messages: [{ role: 'user', content: prompt }],
  max_tokens: 2000
});
```

## Go
```go
resp, err := client.CreateChatCompletion(
    context.Background(),
    openai.ChatCompletionRequest{
        Model: openai.GPT3Dot5Turbo,
        Messages: []openai.ChatCompletionMessage{{Role: "user", Content: prompt}},
        MaxTokens: 2000,
    },
)
```

## Rust
```rust
let request = CreateChatCompletionRequestArgs::default()
    .model("gpt-3.5-turbo")
    .messages(vec![ChatCompletionRequestMessage::User(prompt)])
    .max_tokens(2000)
    .build()?;
```
""",
            RecommendationType.MODEL_DOWNGRADE.value: """
# Implementation Guide: Model Downgrade

## Python
```python
# Route requests intelligently
def get_model_for_task(task_complexity):
    if task_complexity == "simple":
        return "gpt-3.5-turbo"  # 85% cheaper
    else:
        return "gpt-4"

model = get_model_for_task("simple")
response = openai.ChatCompletion.create(model=model, ...)
```

## Node.js
```javascript
function getModelForTask(taskComplexity) {
  return taskComplexity === 'simple' ? 'gpt-3.5-turbo' : 'gpt-4';
}

const model = getModelForTask('simple');
const response = await openai.createChatCompletion({ model, ... });
```

## Go
```go
func getModelForTask(complexity string) string {
    if complexity == "simple" {
        return openai.GPT3Dot5Turbo
    }
    return openai.GPT4
}
```

## Rust
```rust
fn get_model_for_task(complexity: &str) -> &str {
    match complexity {
        "simple" => "gpt-3.5-turbo",
        _ => "gpt-4",
    }
}
```
""",
            RecommendationType.CACHING.value: """
# Implementation Guide: Prompt Caching

## Python (with Redis)
```python
import redis
import hashlib
import json

cache = redis.Redis(host='localhost', port=6379)

def cached_completion(prompt):
    # Generate cache key
    key = f"llm:{hashlib.sha256(prompt.encode()).hexdigest()}"

    # Check cache
    cached = cache.get(key)
    if cached:
        return json.loads(cached)

    # Call API
    response = openai.ChatCompletion.create(...)

    # Cache result (24 hour TTL)
    cache.setex(key, 86400, json.dumps(response))

    return response
```

## Node.js (with Redis)
```javascript
import Redis from 'ioredis';
import crypto from 'crypto';

const redis = new Redis();

async function cachedCompletion(prompt) {
  const key = `llm:${crypto.createHash('sha256').update(prompt).digest('hex')}`;

  const cached = await redis.get(key);
  if (cached) return JSON.parse(cached);

  const response = await openai.createChatCompletion(...);
  await redis.setex(key, 86400, JSON.stringify(response));

  return response;
}
```
""",
            RecommendationType.PROMPT_COMPRESSION.value: """
# Implementation Guide: Prompt Compression

## Techniques

### 1. Remove redundant examples
```python
# Before (verbose)
prompt = "Examples:\\n1. Input: X, Output: Y\\n2. Input: A, Output: B\\n..."

# After (concise)
prompt = "Task: Transform input to output. Format: JSON"
```

### 2. Use structured formats
```python
# Before
prompt = "Please analyze the following and tell me..."

# After
prompt = '{"task": "analyze", "input": "..."}'
```

### 3. Eliminate filler words
```python
# Before
prompt = "I would like you to please help me understand..."

# After
prompt = "Explain: ..."
```

### 4. Use abbreviations
```python
# Before
prompt = "Calculate the total sum of all values"

# After
prompt = "Sum values"
```
""",
            RecommendationType.BATCHING.value: """
# Implementation Guide: Request Batching

## Python
```python
import asyncio

async def batch_completions(prompts):
    # Collect requests over 100ms window
    await asyncio.sleep(0.1)

    # Send as batch
    tasks = [
        openai.ChatCompletion.acreate(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": p}]
        )
        for p in prompts
    ]

    results = await asyncio.gather(*tasks)
    return results

# Usage
prompts = collect_prompts_from_queue()
results = await batch_completions(prompts)
```

## Node.js
```javascript
async function batchCompletions(prompts) {
  // Wait 100ms to collect requests
  await new Promise(resolve => setTimeout(resolve, 100));

  // Send as batch
  const promises = prompts.map(p =>
    openai.createChatCompletion({
      model: 'gpt-3.5-turbo',
      messages: [{ role: 'user', content: p }]
    })
  );

  return await Promise.all(promises);
}
```
""",
            RecommendationType.SEMANTIC_CACHING.value: """
# Implementation Guide: Semantic Caching

Semantic caching stores LLM responses and retrieves them for semantically similar
(not just identical) prompts, dramatically increasing cache hit rates.

## Python (with Redis + sentence-transformers)
```python
import redis
import json
import numpy as np
from sentence_transformers import SentenceTransformer

model = SentenceTransformer('all-MiniLM-L6-v2')
cache = redis.Redis(host='localhost', port=6379)

SIMILARITY_THRESHOLD = 0.92

def semantic_cached_completion(prompt: str):
    embedding = model.encode(prompt).tolist()

    # Search stored embeddings for a close match
    for key in cache.scan_iter("sem:*"):
        entry = json.loads(cache.get(key))
        stored_emb = np.array(entry["embedding"])
        similarity = np.dot(embedding, stored_emb) / (
            np.linalg.norm(embedding) * np.linalg.norm(stored_emb)
        )
        if similarity >= SIMILARITY_THRESHOLD:
            return entry["response"]  # cache hit

    # Cache miss — call the API
    response = openai.ChatCompletion.create(
        model="gpt-4", messages=[{"role": "user", "content": prompt}]
    )
    result = response.choices[0].message.content

    # Store embedding + response
    import hashlib, time
    key = f"sem:{hashlib.sha256(prompt.encode()).hexdigest()}"
    cache.setex(key, 86400, json.dumps({"embedding": embedding, "response": result}))

    return result
```

## Node.js (with Redis + openai embeddings)
```javascript
import { createClient } from 'redis';
import OpenAI from 'openai';

const redis = createClient();
const openai = new OpenAI();
const THRESHOLD = 0.92;

function cosineSimilarity(a, b) {
  const dot = a.reduce((sum, v, i) => sum + v * b[i], 0);
  const normA = Math.sqrt(a.reduce((s, v) => s + v * v, 0));
  const normB = Math.sqrt(b.reduce((s, v) => s + v * v, 0));
  return dot / (normA * normB);
}

async function semanticCachedCompletion(prompt) {
  const { data } = await openai.embeddings.create({
    model: 'text-embedding-3-small', input: prompt,
  });
  const embedding = data[0].embedding;

  for await (const key of redis.scanIterator({ MATCH: 'sem:*' })) {
    const entry = JSON.parse(await redis.get(key));
    if (cosineSimilarity(embedding, entry.embedding) >= THRESHOLD) {
      return entry.response;
    }
  }

  const completion = await openai.chat.completions.create({
    model: 'gpt-4', messages: [{ role: 'user', content: prompt }],
  });
  const result = completion.choices[0].message.content;

  const key = `sem:${Date.now()}`;
  await redis.setEx(key, 86400, JSON.stringify({ embedding, response: result }));
  return result;
}
```
""",
        }

        return guides.get(recommendation_type, "Implementation guide not available.")
