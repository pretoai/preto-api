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
        Skips recommendations that match already dismissed, implemented, or snoozed ones
        (matched by type + title) to avoid regenerating acted-upon recommendations.

        Args:
            workspace_id: Workspace ID
            lookback_days: Days to analyze (default: 30)

        Returns:
            List of created recommendation IDs
        """
        # Gather existing recommendations with row-level lock (RC-03)
        existing_non_active = await self.recommendation_repo.get_workspace_recommendations_for_update(
            workspace_id,
        )
        # Build a set of (type, title) for dismissed/implemented/snoozed recs
        excluded_keys: set[tuple[str, str]] = set()
        for rec in existing_non_active:
            if rec.status in (
                RecommendationStatus.DISMISSED.value,
                RecommendationStatus.IMPLEMENTED.value,
                "snoozed",
            ):
                excluded_keys.add((rec.type, rec.title))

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

        # Create recommendation records, skipping duplicates of acted-upon recs
        created_ids = []
        for rec_data in recommendations:
            # Skip if this recommendation was already dismissed/implemented/snoozed
            rec_key = (rec_data.get("type", ""), rec_data.get("title", ""))
            if rec_key in excluded_keys:
                continue

            # Add implementation guide
            rec_data["implementation_guide"] = self._generate_implementation_guide(
                rec_data["type"]
            )

            # Set expiry (30 days from now)
            rec_data["expires_at"] = datetime.now(UTC) + timedelta(days=30)
            rec_data["workspace_id"] = workspace_id

            # Strip engine-internal fields not present on the DB model
            for _internal in ("is_ml_enhanced", "composite_score", "feature_tags", "rules"):
                rec_data.pop(_internal, None)

            recommendation = await self.recommendation_repo.create(**rec_data)
            if recommendation is not None:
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
                "remind_at": rec.remind_at.isoformat() if rec.remind_at else None,
                "dismissal_reason": rec.dismissal_reason,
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
        recommendation = await self.recommendation_repo.get_by_id_for_update(recommendation_id)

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
        recommendation = await self.recommendation_repo.get_by_id_for_update(recommendation_id)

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

    async def snooze_recommendation(
        self,
        recommendation_id: int,
        user_id: int,
        remind_at: str,
    ) -> dict:
        """Snooze recommendation until a future date."""
        from datetime import datetime as dt

        recommendation = await self.recommendation_repo.get_by_id_for_update(recommendation_id)

        if not recommendation:
            raise ValueError("Recommendation not found")

        if recommendation.status not in (
            RecommendationStatus.ACTIVE.value,
            "snoozed",
        ):
            raise ValueError("Only active or snoozed recommendations can be snoozed")

        remind_dt = dt.fromisoformat(remind_at)
        recommendation.status = "snoozed"
        recommendation.remind_at = remind_dt

        await self.db.flush()
        await self.db.refresh(recommendation)
        await self.db.commit()

        return {
            "id": recommendation.id,
            "status": recommendation.status,
            "remind_at": recommendation.remind_at.isoformat(),
        }

    async def update_savings(
        self,
        recommendation_id: int,
        actual_savings_cents_monthly: int,
    ) -> dict:
        """Update actual savings for implemented recommendation."""
        recommendation = await self.recommendation_repo.get_by_id_for_update(recommendation_id)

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
            RecommendationType.RETRY_STORM.value: """
# Implementation Guide: Retry Storm Mitigation

## Python (rate limiting with semaphore)
```python
import asyncio
from openai import RateLimitError

_semaphore = asyncio.Semaphore(5)  # Limit concurrent requests

async def rate_limited_completion(prompt: str, model: str = "gpt-4o"):
    async with _semaphore:
        for attempt in range(5):
            try:
                return await openai.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                )
            except RateLimitError:
                wait = (2 ** attempt) + random.uniform(0, 1)
                await asyncio.sleep(wait)
        raise Exception("Max retries exceeded")
```

## Add a fallback provider
```python
async def completion_with_fallback(prompt: str):
    try:
        return await openai_client.chat.completions.create(...)
    except RateLimitError:
        return await anthropic_client.messages.create(...)
```
""",
            RecommendationType.TOKEN_WASTE.value: """
# Implementation Guide: Reduce Token Waste

## Audit your prompts
```python
import tiktoken
enc = tiktoken.get_encoding("cl100k_base")

# Measure input/output ratio
input_tokens = len(enc.encode(prompt))
output_tokens = len(enc.encode(response))
print(f"Ratio: {input_tokens}:{output_tokens} = {input_tokens/output_tokens:.0f}:1")
```

## Techniques to reduce input tokens
```python
# 1. Remove verbose instructions
# Before: "Please carefully analyze the following text and provide..."
# After: "Analyze:"

# 2. Use structured input instead of prose
prompt = json.dumps({"task": "classify", "text": text, "labels": ["pos", "neg"]})

# 3. Summarize context before sending
summary = await get_summary(long_document)
response = await openai.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": f"Based on: {summary}\nQuestion: {question}"}],
)
```
""",
            RecommendationType.OFF_PEAK_BATCH.value: """
# Implementation Guide: Batch API for Automated Workloads

## OpenAI Batch API (50% discount)
```python
import openai

# Create a batch file
batch_requests = [
    {"custom_id": f"req-{i}", "method": "POST", "url": "/v1/chat/completions",
     "body": {"model": "gpt-4o", "messages": [{"role": "user", "content": prompt}]}}
    for i, prompt in enumerate(prompts)
]

# Upload and submit batch
batch_file = openai.files.create(file=jsonl_bytes, purpose="batch")
batch = openai.batches.create(input_file_id=batch_file.id, endpoint="/v1/chat/completions",
                               completion_window="24h")

# Poll for completion
result = openai.batches.retrieve(batch.id)
```
""",
            RecommendationType.MODEL_VERSION_LAG.value: """
# Implementation Guide: Upgrade Deprecated Models

## Simple model replacement
```python
# Before
response = openai.chat.completions.create(model="gpt-4-0613", ...)

# After — drop-in replacement with better performance
response = openai.chat.completions.create(model="gpt-4o", ...)
```

## Gradual migration with A/B testing
```python
import random

def get_model(use_new: bool = None):
    if use_new is None:
        use_new = random.random() < 0.5  # 50/50 split
    return "gpt-4o" if use_new else "gpt-4-0613"
```

**Note:** Deprecated models may be removed without notice. Migrate promptly.
""",
            RecommendationType.CONTEXT_WINDOW_WASTE.value: """
# Implementation Guide: Reduce Context Window Waste

## Switch to a smaller-context model
```python
# Before: paying for 128k context but using <10%
response = openai.chat.completions.create(model="gpt-4-turbo", ...)

# After: use standard model (cheaper per-token pricing)
response = openai.chat.completions.create(model="gpt-4o-mini", ...)
```

## Dynamic model selection based on input size
```python
import tiktoken
enc = tiktoken.get_encoding("cl100k_base")

def select_model(prompt: str) -> str:
    token_count = len(enc.encode(prompt))
    if token_count > 16000:
        return "gpt-4-turbo"  # Large context needed
    return "gpt-4o-mini"      # Standard context sufficient
```
""",
            RecommendationType.STREAMING_WASTE.value: """
# Implementation Guide: Disable Unnecessary Streaming

## Non-streaming request (faster for short outputs)
```python
# Before: streaming enabled for all requests
response = openai.chat.completions.create(
    model="gpt-4o", messages=messages, stream=True
)

# After: disable streaming for non-interactive use cases
response = openai.chat.completions.create(
    model="gpt-4o", messages=messages, stream=False
)
result = response.choices[0].message.content
```

## Conditional streaming
```python
def completion(prompt: str, interactive: bool = False):
    return openai.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": prompt}],
        stream=interactive,  # Only stream for user-facing responses
    )
```
""",
            RecommendationType.CROSS_PROVIDER_SAVINGS.value: """
# Implementation Guide: Cross-Provider Migration

## Abstract your LLM calls
```python
from litellm import completion  # or use your own abstraction

# Unified interface across providers
response = completion(
    model="anthropic/claude-3-5-sonnet-20241022",  # Was: openai/gpt-4o
    messages=[{"role": "user", "content": prompt}],
)
```

## Provider-agnostic wrapper
```python
class LLMClient:
    def __init__(self, provider: str = "openai"):
        self.provider = provider

    async def complete(self, prompt: str) -> str:
        if self.provider == "anthropic":
            resp = await anthropic.messages.create(model="claude-3-5-sonnet", ...)
            return resp.content[0].text
        else:
            resp = await openai.chat.completions.create(model="gpt-4o", ...)
            return resp.choices[0].message.content
```
""",
            RecommendationType.PROMPT_TEMPLATE_DEDUP.value: """
# Implementation Guide: Consolidate Prompt Templates

## Identify and unify templates
```python
# Before: multiple similar templates
template_v1 = "Summarize this text: {text}"
template_v2 = "Please summarize the following text: {text}"
template_v3 = "Provide a summary of: {text}"

# After: single canonical template
SUMMARIZE_TEMPLATE = "Summarize: {text}"
```

## Add caching for unified templates
```python
import hashlib, redis

cache = redis.Redis()

def cached_completion(template: str, **kwargs) -> str:
    prompt = template.format(**kwargs)
    key = f"llm:{hashlib.sha256(prompt.encode()).hexdigest()}"
    cached = cache.get(key)
    if cached:
        return cached if isinstance(cached, str) else cached.decode()
    result = openai.chat.completions.create(...)
    cache.setex(key, 3600, result)
    return result
```
""",
            RecommendationType.EMBEDDING_DIMENSION_REDUCTION.value: """
# Implementation Guide: Switch to Smaller Embedding Model

## Direct replacement
```python
# Before: text-embedding-3-large ($0.13/1M tokens, 3072 dimensions)
response = openai.embeddings.create(
    model="text-embedding-3-large",
    input=text,
)

# After: text-embedding-3-small ($0.02/1M tokens, 1536 dimensions)
response = openai.embeddings.create(
    model="text-embedding-3-small",
    input=text,
)
```

## With dimension reduction (if you need compatibility)
```python
# text-embedding-3-large supports native dimension reduction
response = openai.embeddings.create(
    model="text-embedding-3-large",
    input=text,
    dimensions=256,  # Reduce from 3072 to 256
)
```

**Note:** You must re-embed all existing vectors when switching models.
""",
            RecommendationType.SEMANTIC_CACHING.value: """
# Implementation Guide: Semantic Caching

## Python (with embeddings + vector similarity)
```python
import hashlib
import numpy as np
import redis
import json

cache = redis.Redis()

async def get_embedding(text: str) -> list[float]:
    resp = await openai.embeddings.create(model="text-embedding-3-small", input=text)
    return resp.data[0].embedding

def cosine_similarity(a: list[float], b: list[float]) -> float:
    a, b = np.array(a), np.array(b)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

async def semantic_cached_completion(prompt: str, threshold: float = 0.95):
    embedding = await get_embedding(prompt)

    # Check cache for semantically similar prompts
    for key in cache.scan_iter("sem:*"):
        entry = json.loads(cache.get(key))
        if cosine_similarity(embedding, entry["embedding"]) > threshold:
            return entry["response"]

    # Cache miss — call LLM
    response = await openai.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": prompt}],
    )
    result = response.choices[0].message.content

    cache_key = f"sem:{hashlib.sha256(prompt.encode()).hexdigest()}"
    cache.setex(cache_key, 3600, json.dumps({"embedding": embedding, "response": result}))
    return result
```
""",
            RecommendationType.CONTEXT_STUFFING.value: """
# Implementation Guide: Reduce Context Stuffing

## Chunk and summarize long documents
```python
import tiktoken

enc = tiktoken.get_encoding("cl100k_base")

def chunk_text(text: str, max_tokens: int = 2000) -> list[str]:
    tokens = enc.encode(text)
    return [enc.decode(tokens[i:i+max_tokens]) for i in range(0, len(tokens), max_tokens)]

async def summarize_then_query(document: str, question: str) -> str:
    chunks = chunk_text(document)

    # Summarize each chunk
    summaries = []
    for chunk in chunks:
        resp = await openai.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": f"Summarize:\\n{chunk}"}],
        )
        summaries.append(resp.choices[0].message.content)

    # Query against summaries (much fewer tokens)
    context = "\\n".join(summaries)
    resp = await openai.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": f"Context:\\n{context}\\n\\nQuestion: {question}"}],
    )
    return resp.choices[0].message.content
```

## Use RAG instead of stuffing full documents
```python
# Index documents in a vector store, retrieve only relevant chunks
results = vector_store.similarity_search(question, k=3)
context = "\\n".join(r.page_content for r in results)
```
""",
            RecommendationType.TTS_MODEL_DOWNGRADE.value: """
# Implementation Guide: TTS Model Downgrade

## Switch to a cheaper TTS model
```python
# Before: using premium TTS model
response = openai.audio.speech.create(
    model="tts-1-hd",    # Higher quality, higher cost
    voice="alloy",
    input="Hello world",
)

# After: use standard TTS model (50% cheaper)
response = openai.audio.speech.create(
    model="tts-1",        # Standard quality, lower cost
    voice="alloy",
    input="Hello world",
)
```

## Dynamic model selection based on use case
```python
def get_tts_model(use_case: str) -> str:
    # Use HD only for customer-facing audio
    if use_case in ("marketing", "customer_support"):
        return "tts-1-hd"
    return "tts-1"  # Internal, testing, or draft audio
```
""",
            RecommendationType.TTS_DUPLICATE.value: """
# Implementation Guide: Cache Duplicate TTS Requests

## Python (cache audio output by input text hash)
```python
import hashlib
import redis

cache = redis.Redis()

async def cached_tts(text: str, voice: str = "alloy") -> bytes:
    key = f"tts:{voice}:{hashlib.sha256(text.encode()).hexdigest()}"

    cached = cache.get(key)
    if cached:
        return cached

    response = openai.audio.speech.create(
        model="tts-1",
        voice=voice,
        input=text,
    )
    audio_bytes = response.content

    # Cache for 7 days (audio doesn't change)
    cache.setex(key, 604800, audio_bytes)
    return audio_bytes
```

## Pre-generate common phrases
```python
COMMON_PHRASES = ["Welcome back", "Your order is ready", "Thank you"]

async def warm_tts_cache():
    for phrase in COMMON_PHRASES:
        await cached_tts(phrase)
```
""",
            RecommendationType.AGENT_RUN_ANOMALY.value: """
# Implementation Guide: Agent Run Cost Guardrails

## Set per-run budget limits
```python
class AgentRunner:
    def __init__(self, max_cost_usd: float = 1.0, max_steps: int = 20):
        self.max_cost = max_cost_usd
        self.max_steps = max_steps
        self.total_cost = 0.0
        self.steps = 0

    async def run_step(self, prompt: str) -> str:
        if self.steps >= self.max_steps:
            raise RuntimeError(f"Agent exceeded {self.max_steps} step limit")
        if self.total_cost >= self.max_cost:
            raise RuntimeError(f"Agent exceeded ${self.max_cost} budget")

        response = await openai.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
        )
        self.total_cost += response.usage.total_tokens * 0.000005  # Estimate
        self.steps += 1
        return response.choices[0].message.content
```

## Monitor agent loops
```python
# Track unique tool calls to detect loops
seen_actions = set()

async def detect_loop(action: str) -> bool:
    if action in seen_actions:
        return True  # Possible loop — consider breaking
    seen_actions.add(action)
    return False
```
""",
            RecommendationType.GEMINI_FLASH_LITE_DOWNGRADE.value: """
# Implementation Guide: Gemini Flash-Lite Downgrade

## Switch to Gemini 2.5 Flash-Lite for simple tasks
```python
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_GEMINI_KEY",
    base_url="https://proxy.preto.ai/v1/gemini-openai",
)

# Use Flash-Lite for classification / extraction (90% cheaper)
response = client.chat.completions.create(
    model="gemini-2.5-flash-lite",
    messages=[{"role": "user", "content": "Classify sentiment: " + text}],
)
```

## Route by task complexity
```python
def select_gemini_model(task: str) -> str:
    simple_tasks = {"classify", "extract", "summarize_short"}
    return "gemini-2.5-flash-lite" if task in simple_tasks else "gemini-2.5-flash"
```
""",
            RecommendationType.GEMINI_BATCH_API_OPPORTUNITY.value: """
# Implementation Guide: Gemini Batch API

## Submit a batch job (50% cost reduction)
```python
import google.generativeai as genai

genai.configure(api_key="YOUR_GEMINI_KEY")

# Create inline batch — up to 50% cheaper than real-time
batch = genai.create_batch_job(
    model="gemini-2.5-flash",
    requests=[
        {"contents": [{"parts": [{"text": prompt}]}]}
        for prompt in prompts
    ],
)

# Poll until complete
import time
while batch.state.name not in ("JOB_STATE_SUCCEEDED", "JOB_STATE_FAILED"):
    time.sleep(30)
    batch = genai.get_batch_job(batch.name)

results = list(genai.list_batch_job_results(batch.name))
```

## Via Preto proxy (/v1/gemini/batches)
```bash
curl https://proxy.preto.ai/v1/gemini/batches \\
  -H "x-goog-api-key: YOUR_GEMINI_KEY" \\
  -H "X-Preto-Key: YOUR_PRETO_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"model": "gemini-2.5-flash", "requests": [...]}'
```
""",
            RecommendationType.GEMINI_THINKING_TOKEN_WASTE.value: """
# Implementation Guide: Disable Unnecessary Thinking Tokens

## Disable thinking for simple tasks
```python
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_GEMINI_KEY",
    base_url="https://proxy.preto.ai/v1/gemini-openai",
)

# Disable thinking for straightforward tasks
response = client.chat.completions.create(
    model="gemini-2.5-flash",
    messages=[{"role": "user", "content": prompt}],
    extra_body={"thinking_config": {"thinking_budget": 0}},
)
```

## Use thinking selectively
```python
def needs_thinking(task_type: str) -> int:
    # Return thinking budget tokens; 0 disables thinking.
    deep_tasks = {"math", "coding", "reasoning", "analysis"}
    return 1024 if task_type in deep_tasks else 0
```
""",
            RecommendationType.GEMINI_CONTEXT_CACHING_SIGNAL.value: """
# Implementation Guide: Gemini Context Caching

## Cache a large system prompt / document
```python
import google.generativeai as genai

genai.configure(api_key="YOUR_GEMINI_KEY")

# Create a cached content object (valid for up to 1 hour by default)
cache = genai.caching.CachedContent.create(
    model="gemini-2.5-flash",
    contents=[{
        "parts": [{"text": large_system_document}],
        "role": "user",
    }],
    ttl="3600s",
)

# Reuse the cache for all requests in the session
model = genai.GenerativeModel.from_cached_content(cached_content=cache)
response = model.generate_content("Summarize the key points.")
```

## Identify cacheable prefixes in your prompts
```python
# If > 50% of token budget is a fixed prefix, it's a good cache candidate
def should_cache(system_prompt: str, avg_user_tokens: int) -> bool:
    system_tokens = len(system_prompt) // 4  # rough estimate
    return system_tokens > avg_user_tokens * 2
```
""",
            RecommendationType.GEMINI_LONG_CONTEXT_COST.value: """
# Implementation Guide: Gemini Long-Context Cost Optimisation

Gemini Pro and Flash charge **2× the standard rate** for requests where input tokens exceed
200,000 tokens. Keeping inputs below this threshold halves your per-request cost.

## Compress or paginate long documents

```python
import tiktoken  # or google.generativeai token counter

MAX_SAFE_TOKENS = 190_000  # 10K safety margin below the 200K threshold

def truncate_context(text: str, model: str = "gemini-2.5-flash") -> str:
    # Rough estimate: 1 token ≈ 4 characters for English text
    estimated_tokens = len(text) // 4
    if estimated_tokens <= MAX_SAFE_TOKENS:
        return text
    # Keep first MAX_SAFE_TOKENS * 4 characters
    return text[: MAX_SAFE_TOKENS * 4]

response = client.chat.completions.create(
    model="gemini-2.5-flash",
    messages=[{"role": "user", "content": truncate_context(long_document)}],
)
```

## Use Gemini Context Caching for large fixed prefixes

If you have a large, reusable system prompt or document that pushes you over 200K, cache it
instead of re-sending it each turn:

```python
import google.generativeai as genai

genai.configure(api_key="YOUR_GEMINI_KEY")

# Cache the large context once — billed at 0.25x standard rate
cache = genai.caching.CachedContent.create(
    model="models/gemini-2.5-flash",
    contents=[{"parts": [{"text": large_document}], "role": "user"}],
    ttl="3600s",
)
model = genai.GenerativeModel.from_cached_content(cached_content=cache)
response = model.generate_content("Summarize the key risks.")
```

## Split large requests into chunks

```python
def process_in_chunks(document: str, chunk_chars: int = 600_000) -> list[str]:
    \"\"\"Process a long document in chunks that stay under 200K tokens.\"\"\"
    chunks = [document[i:i + chunk_chars] for i in range(0, len(document), chunk_chars)]
    results = []
    for chunk in chunks:
        resp = client.chat.completions.create(
            model="gemini-2.5-flash",
            messages=[{"role": "user", "content": f"Analyse this section:\\n{chunk}"}],
        )
        results.append(resp.choices[0].message.content)
    return results
```
""",
        }

        return guides.get(recommendation_type, "Implementation guide not available.")
