"""Data export task for GDPR compliance (Gap #5 CRITICAL)."""

import asyncio
import json
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.data_export_task.export_workspace_data_task")
def export_workspace_data_task(workspace_id: int, requested_by_user_id: int, export_id: str) -> dict:
    """
    Export all workspace data for GDPR compliance (Gap #5 CRITICAL).

    Exports:
    - Workspace metadata
    - Team members
    - API keys (encrypted hashes, not decrypted)
    - Alert rules and events
    - Recommendations
    - Request logs (if privacy allows)
    - Usage data

    Upload to temporary storage and email download link.

    Args:
        workspace_id: Workspace ID
        requested_by_user_id: User requesting export
        export_id: Unique export ID

    Returns:
        Dict with export status
    """
    return asyncio.run(_export_workspace_data(workspace_id, requested_by_user_id, export_id))


async def _export_workspace_data(workspace_id: int, requested_by_user_id: int, export_id: str) -> dict:
    """Async implementation of data export."""
    from sqlalchemy import select

    from app.core.clickhouse import get_clickhouse_client
    from app.models.alert_event import AlertEvent
    from app.models.alert_rule import AlertRule
    from app.models.preto_api_key import PretoAPIKey
    from app.models.recommendation import Recommendation
    from app.models.stored_provider_key import StoredProviderKey
    from app.models.user import User
    from app.models.workspace import Workspace
    from app.models.workspace_member import WorkspaceMember

    # Create async engine
    engine = create_async_engine(settings.database_url)
    export_data = {
        "export_id": export_id,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "workspace_id": workspace_id,
    }

    async with engine.begin() as conn:
        # Workspace metadata
        result = await conn.execute(select(Workspace).where(Workspace.id == workspace_id))
        workspace = result.scalar_one_or_none()

        if not workspace:
            return {"error": "Workspace not found", "export_id": export_id}

        export_data["workspace"] = {
            "id": workspace.id,
            "name": workspace.name,
            "slug": workspace.slug,
            "plan": workspace.plan,
            "timezone": workspace.timezone,
            "monthly_budget": workspace.monthly_budget,
            "created_at": workspace.created_at.isoformat(),
        }

        # Team members
        result = await conn.execute(
            select(WorkspaceMember, User)
            .join(User, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == workspace_id)
        )
        members = result.all()

        export_data["team_members"] = [
            {
                "email": user.email,
                "name": user.name,
                "role": member.role,
                "joined_at": member.created_at.isoformat(),
            }
            for member, user in members
        ]

        # API keys (hashes only, not decrypted)
        result = await conn.execute(
            select(PretoAPIKey).where(PretoAPIKey.workspace_id == workspace_id)
        )
        preto_keys = result.scalars().all()

        export_data["preto_api_keys"] = [
            {
                "name": key.name,
                "key_prefix": key.key_prefix,
                "hint": key.hint,
                "is_active": key.is_active,
                "created_at": key.created_at.isoformat(),
            }
            for key in preto_keys
        ]

        # Provider keys (encrypted, not decrypted)
        result = await conn.execute(
            select(StoredProviderKey).where(StoredProviderKey.workspace_id == workspace_id)
        )
        provider_keys = result.scalars().all()

        export_data["provider_keys"] = [
            {
                "provider": key.provider,
                "name": key.name,
                "hint": key.key_hint,
                "is_active": key.is_active,
                "created_at": key.created_at.isoformat(),
            }
            for key in provider_keys
        ]

        # Alert rules
        result = await conn.execute(
            select(AlertRule).where(AlertRule.workspace_id == workspace_id)
        )
        alert_rules = result.scalars().all()

        export_data["alert_rules"] = [
            {
                "name": rule.name,
                "type": rule.type,
                "threshold_config": rule.threshold_config,
                "channels": rule.channels,
                "is_active": rule.is_active,
                "created_at": rule.created_at.isoformat(),
            }
            for rule in alert_rules
        ]

        # Alert events
        result = await conn.execute(
            select(AlertEvent).where(AlertEvent.workspace_id == workspace_id).limit(1000)
        )
        alert_events = result.scalars().all()

        export_data["alert_events"] = [
            {
                "type": event.type,
                "severity": event.severity,
                "title": event.title,
                "message": event.message,
                "acknowledged": event.acknowledged,
                "created_at": event.created_at.isoformat(),
            }
            for event in alert_events
        ]

        # Recommendations
        result = await conn.execute(
            select(Recommendation).where(Recommendation.workspace_id == workspace_id)
        )
        recommendations = result.scalars().all()

        export_data["recommendations"] = [
            {
                "type": rec.type,
                "title": rec.title,
                "description": rec.description,
                "status": rec.status,
                "potential_savings_cents": rec.potential_savings_cents,
                "created_at": rec.created_at.isoformat(),
            }
            for rec in recommendations
        ]

    await engine.dispose()

    # Export ClickHouse data (if privacy allows)
    if workspace.log_prompts_and_completions:
        ch_client = get_clickhouse_client()
        query = """
        SELECT timestamp, model, feature, prompt_tokens, completion_tokens, total_cost_cents
        FROM llm_requests
        WHERE workspace_id = %(workspace_id)s
        ORDER BY timestamp DESC
        LIMIT 10000
        """
        result = ch_client.execute(query, {"workspace_id": workspace_id})

        export_data["request_logs"] = [
            {
                "timestamp": row[0].isoformat() if row[0] else None,
                "model": row[1],
                "feature": row[2],
                "prompt_tokens": row[3],
                "completion_tokens": row[4],
                "total_cost_cents": row[5],
            }
            for row in result
        ]
    else:
        export_data["request_logs"] = "Privacy setting disabled - logs not included"

    # Save export to JSON file (in production, upload to S3)
    export_json = json.dumps(export_data, indent=2)
    export_size_bytes = len(export_json.encode("utf-8"))

    # TODO: Upload to S3 and generate presigned URL
    # TODO: Send email with download link
    # Email template: data_export_ready.html

    return {
        "export_id": export_id,
        "workspace_id": workspace_id,
        "export_size_bytes": export_size_bytes,
        "status": "completed",
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
