"""Recommendation detection task (nightly).

Dispatches per-workspace subtasks for independent retry/timeout isolation (RC-08).
Uses a Redis distributed lock to prevent overlapping runs (RC-02).
Routes through RecommendationService to respect dismissed/implemented/snoozed
exclusions (RC-01, RC-03).
"""

import asyncio
import logging
from datetime import UTC, datetime

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.workers.tasks.recommendation_task.detect_recommendations_task",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def detect_recommendations_task(self) -> dict:
    """
    Detect cost optimization recommendations (nightly at 03:00 UTC).

    Fans out per-workspace subtasks for independent retry/timeout (RC-08).
    Uses distributed lock to prevent overlapping runs (RC-02).

    Returns:
        Dict with dispatch stats
    """
    return asyncio.run(_dispatch_workspace_tasks())


@celery_app.task(
    name="app.workers.tasks.recommendation_task.detect_recommendations_for_workspace",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
    soft_time_limit=120,
    time_limit=180,
)
def detect_recommendations_for_workspace(self, workspace_id: int) -> dict:
    """Per-workspace subtask (RC-08). Each workspace gets its own retry budget."""
    return asyncio.run(_process_single_workspace(workspace_id))


async def _dispatch_workspace_tasks() -> dict:
    """Acquire lock, gather active workspaces, fan out subtasks."""
    from sqlalchemy import select

    from app.core.redis import acquire_lock, release_lock
    from app.models.workspace import Workspace
    from app.workers.db import worker_session

    # RC-02: Acquire distributed lock to prevent overlapping runs
    lock_key = "lock:recommendation_task"
    if not await acquire_lock(lock_key, timeout=600):
        logger.warning("recommendation_task already running, skipping this run")
        return {
            "status": "skipped",
            "reason": "another instance is running",
            "skipped_at": datetime.now(UTC).isoformat(),
        }

    try:
        async with worker_session() as db:
            result = await db.execute(
                select(Workspace.id).where(Workspace.is_active == True)  # noqa: E712
            )
            workspace_ids = [row[0] for row in result.all()]

        # RC-08: Fan out per-workspace subtasks
        for wid in workspace_ids:
            detect_recommendations_for_workspace.delay(wid)

        return {
            "status": "dispatched",
            "workspaces_dispatched": len(workspace_ids),
            "dispatched_at": datetime.now(UTC).isoformat(),
        }

    finally:
        await release_lock(lock_key)


async def _process_single_workspace(workspace_id: int) -> dict:
    """Process recommendations for a single workspace in its own session."""
    from app.core.redis import get_cache, set_cache
    from app.services.recommendation_service import RecommendationService
    from app.workers.db import worker_session

    # RC-12: Idempotency guard — skip if already processed today
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    idempotency_key = f"rec_task:workspace:{workspace_id}:date:{today}"
    if await get_cache(idempotency_key):
        logger.info("Workspace %s already processed today, skipping (RC-12)", workspace_id)
        return {
            "workspace_id": workspace_id,
            "status": "skipped",
            "reason": "already processed today",
        }

    try:
        async with worker_session() as db:
            service = RecommendationService(db)
            created_ids = await service.generate_recommendations_for_workspace(
                workspace_id,
                lookback_days=7,
            )

        # Mark as processed for today (TTL 24h)
        await set_cache(idempotency_key, "1", ttl=86400)

        # Notifications for new recommendations
        if created_ids:
            await _create_recommendation_notifications(workspace_id, created_ids)

        return {
            "workspace_id": workspace_id,
            "recommendations_created": len(created_ids),
            "processed_at": datetime.now(UTC).isoformat(),
        }

    except Exception as e:
        logger.error(
            "Error generating recommendations for workspace %s: %s",
            workspace_id,
            e,
        )
        raise  # Let Celery retry handle it


async def _create_recommendation_notifications(
    workspace_id: int,
    created_ids: list[int],
) -> None:
    """Create in-app AlertEvents for new recommendations; send billing alert if needed."""
    from sqlalchemy import select

    from app.core.redis import get_cache, set_cache
    from app.models.alert_event import AlertEvent
    from app.models.dev_recommendation import DevRecommendation
    from app.models.user import User
    from app.models.workspace_member import WorkspaceMember
    from app.services.email_service import EmailService
    from app.workers.db import worker_session

    try:
        async with worker_session() as db:
            # Create new-recs in-app notification
            rec_count = len(created_ids)
            db.add(AlertEvent(
                workspace_id=workspace_id,
                type="new_recommendations",
                severity="warning",
                title=f"{rec_count} new recommendation{'s' if rec_count != 1 else ''}",
                message="New cost optimization opportunities detected from recent sessions.",
                event_data={"rec_ids": created_ids},
                channels_notified=["in_app"],
            ))

            # Check for billing_account category recs (Rule 89 / 90)
            billing_result = await db.execute(
                select(DevRecommendation).where(
                    DevRecommendation.id.in_(created_ids),
                    DevRecommendation.rule_category == "billing_account",
                )
            )
            billing_recs = billing_result.scalars().all()

            if billing_recs:
                rate_key = f"ws:{workspace_id}:billing_alert:last_sent"
                already_alerted = await get_cache(rate_key)

                if not already_alerted:
                    # Critical in-app notification
                    db.add(AlertEvent(
                        workspace_id=workspace_id,
                        type="billing_alert",
                        severity="critical",
                        title="You may be paying double for Claude Code",
                        message=(
                            "ANTHROPIC_API_KEY overrides subscription billing — "
                            "you're paying API rates on top of your plan."
                        ),
                        event_data={"rec_ids": [r.id for r in billing_recs]},
                        channels_notified=["email", "in_app"],
                    ))
                    await db.commit()

                    # Send billing alert email to workspace owner
                    owner_result = await db.execute(
                        select(User)
                        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
                        .where(
                            WorkspaceMember.workspace_id == workspace_id,
                            WorkspaceMember.role == "owner",
                        )
                        .limit(1)
                    )
                    owner = owner_result.scalar_one_or_none()
                    if owner and owner.email:
                        try:
                            email_svc = EmailService()
                            await email_svc.send_billing_alert_email(
                                owner.email,
                                owner.email.split("@")[0],
                                {
                                    "plan_name": "your subscription",
                                    "estimated_extra_cost_usd": None,
                                    "dashboard_url": "https://app.preto.ai/developer",
                                    "suppress_url": "https://app.preto.ai/settings/developer",
                                },
                            )
                        except Exception as email_exc:
                            logger.error(
                                "Billing alert email failed ws=%s: %s",
                                workspace_id,
                                email_exc,
                            )

                    # Rate-limit: one billing alert email per workspace per 7 days
                    await set_cache(rate_key, "1", ttl=7 * 24 * 3600)
                else:
                    await db.commit()
            else:
                await db.commit()

    except Exception as exc:
        logger.error(
            "Failed to create recommendation notifications ws=%s: %s",
            workspace_id,
            exc,
        )
