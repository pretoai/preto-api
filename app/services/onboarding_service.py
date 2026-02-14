"""Onboarding service with first request polling."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clickhouse import execute_query
from app.core.redis import get_redis


class OnboardingService:
    """Service for onboarding flow operations."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db

    async def get_onboarding_status(self, workspace_id: int) -> dict:
        """
        Get onboarding status with first request polling.

        Checks:
        1. Has API key been generated? (auto-generated during signup - Gap #11)
        2. Has first request been received? (polls ClickHouse)
        3. Has workspace been configured? (timezone, budget)

        Uses Redis caching to avoid excessive ClickHouse queries.

        Args:
            workspace_id: Workspace ID

        Returns:
            Dict with onboarding status and steps
        """
        from sqlalchemy import select

        from app.models.preto_api_key import PretoAPIKey
        from app.models.workspace import Workspace

        # Get workspace
        result = await self.db.execute(
            select(Workspace).where(Workspace.id == workspace_id)
        )
        workspace = result.scalar_one_or_none()

        if not workspace:
            raise ValueError("Workspace not found")

        # Check if API key exists (auto-generated during signup - Gap #11)
        result = await self.db.execute(
            select(PretoAPIKey).where(
                PretoAPIKey.workspace_id == workspace_id,
                PretoAPIKey.is_active == True,  # noqa: E712
            )
        )
        api_keys = result.scalars().all()
        has_api_key = len(api_keys) > 0
        api_key_hint = api_keys[0].hint if api_keys else None

        # Check if first request received (use Redis cache)
        redis_client = await get_redis()
        cache_key = f"onboarding:{workspace_id}:first_request"

        # Try cache first
        cached_status = await redis_client.get(cache_key)
        if cached_status:
            has_first_request = cached_status.decode() == "true"
        else:
            # Query ClickHouse
            query = """
            SELECT COUNT(*) as request_count
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
            LIMIT 1
            """
            result = execute_query(query, {"workspace_id": workspace_id})
            has_first_request = result.first_row[0] > 0 if result.row_count > 0 else False

            # Cache result for 1 minute
            await redis_client.setex(
                cache_key,
                60,
                "true" if has_first_request else "false",
            )

        # Check workspace configuration
        has_timezone = workspace.timezone != "UTC"  # Default is UTC
        has_budget = workspace.monthly_budget is not None

        # Calculate completion percentage
        steps_completed = sum(
            [
                has_api_key,
                has_first_request,
                has_timezone or has_budget,  # Either timezone or budget
            ]
        )
        total_steps = 3
        completion_percentage = int((steps_completed / total_steps) * 100)

        return {
            "workspace_id": workspace_id,
            "completion_percentage": completion_percentage,
            "steps": {
                "api_key_generated": {
                    "completed": has_api_key,
                    "hint": api_key_hint,
                    "description": "API key auto-generated during signup",
                },
                "first_request_received": {
                    "completed": has_first_request,
                    "description": "Send your first LLM request through Preto proxy",
                    "polling": True,  # Frontend should poll this
                },
                "workspace_configured": {
                    "completed": has_timezone or has_budget,
                    "description": "Configure timezone and monthly budget",
                },
            },
            "is_complete": completion_percentage == 100,
        }

    async def check_first_request(self, workspace_id: int) -> dict:
        """
        Poll for first request (called by frontend every 5 seconds during onboarding).

        Uses Redis cache to minimize ClickHouse load.

        Args:
            workspace_id: Workspace ID

        Returns:
            Dict with first request status and details
        """
        redis_client = await get_redis()
        cache_key = f"onboarding:{workspace_id}:first_request"
        details_key = f"onboarding:{workspace_id}:first_request_details"

        # Check cache
        cached_status = await redis_client.get(cache_key)
        if cached_status and cached_status == "true":
            # Get cached details
            cached_details = await redis_client.get(details_key)
            if cached_details:
                import json

                details = json.loads(cached_details)
                return {"has_request": True, "details": details}

        # Query ClickHouse with timeout
        try:
            query = """
            SELECT
                timestamp,
                model,
                feature,
                total_tokens,
                total_cost_cents
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
            ORDER BY timestamp ASC
            LIMIT 1
            """
            result = execute_query(query, {"workspace_id": workspace_id})
        except Exception as e:
            # ClickHouse error - return no request found
            print(f"⚠️  ClickHouse query failed for workspace {workspace_id}: {e}")
            return {"has_request": False, "details": None}

        if result.row_count > 0:
            row = result.first_row
            details = {
                "timestamp": row[0].isoformat() if row[0] else None,
                "model": row[1],
                "feature": row[2],
                "total_tokens": row[3],
                "total_cost_cents": row[4],
            }

            # Cache for 1 minute
            await redis_client.setex(cache_key, 60, "true")
            import json

            await redis_client.setex(details_key, 60, json.dumps(details))

            return {"has_request": True, "details": details}

        # No request yet
        await redis_client.setex(cache_key, 60, "false")
        return {"has_request": False, "details": None}

    async def get_quick_start_guide(self, workspace_id: int) -> dict:
        """
        Get quick start guide with code examples.

        Returns integration code snippets for popular languages.

        Args:
            workspace_id: Workspace ID

        Returns:
            Dict with code examples
        """
        from sqlalchemy import select

        from app.models.preto_api_key import PretoAPIKey

        # Get first active API key
        result = await self.db.execute(
            select(PretoAPIKey)
            .where(
                PretoAPIKey.workspace_id == workspace_id,
                PretoAPIKey.is_active == True,  # noqa: E712
            )
            .limit(1)
        )
        api_key = result.scalar_one_or_none()

        key_placeholder = "YOUR_PRETO_API_KEY"
        if api_key:
            key_placeholder = f"preto_****{api_key.hint}"

        # Code examples
        examples = {
            "python": f"""# Install Preto SDK
pip install preto-sdk

# Use with OpenAI
from preto import Preto
from openai import OpenAI

preto = Preto(api_key="{key_placeholder}")
client = OpenAI(api_key="your-openai-key")

# Wrap your calls
response = preto.track(
    lambda: client.chat.completions.create(
        model="gpt-4",
        messages=[{{"role": "user", "content": "Hello!"}}]
    ),
    feature="chat",
    end_user_id="user-123"
)
""",
            "typescript": f"""// Install Preto SDK
npm install @preto/sdk

// Use with OpenAI
import {{ Preto }} from '@preto/sdk';
import OpenAI from 'openai';

const preto = new Preto({{ apiKey: '{key_placeholder}' }});
const openai = new OpenAI({{ apiKey: 'your-openai-key' }});

// Wrap your calls
const response = await preto.track(
  () => openai.chat.completions.create({{
    model: 'gpt-4',
    messages: [{{ role: 'user', content: 'Hello!' }}]
  }}),
  {{ feature: 'chat', endUserId: 'user-123' }}
);
""",
            "curl": f"""# Direct API call
curl -X POST https://api.preto.ai/v1/proxy/openai/chat/completions \\
  -H "Authorization: Bearer {key_placeholder}" \\
  -H "Content-Type: application/json" \\
  -d '{{
    "model": "gpt-4",
    "messages": [{{"role": "user", "content": "Hello!"}}],
    "preto_metadata": {{
      "feature": "chat",
      "end_user_id": "user-123"
    }}
  }}'
""",
        }

        return {
            "examples": examples,
            "docs_url": "https://docs.preto.ai/quickstart",
            "api_key_hint": api_key.hint if api_key else None,
        }
