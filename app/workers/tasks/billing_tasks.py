"""Billing background tasks."""

import asyncio
from datetime import UTC, datetime, timedelta

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.billing_tasks.cleanup_halted_subscriptions_task")
def cleanup_halted_subscriptions_task() -> dict:
    """Downgrade workspaces whose Razorpay subscription has been halted for >7 days.

    Razorpay halts a subscription after repeated payment failures.  After 7
    days in the halted state we treat the subscription as effectively
    cancelled and downgrade the workspace to the Free plan.

    Returns:
        Dict with count and list of affected workspace IDs.
    """
    return asyncio.run(_cleanup_halted_subscriptions())


async def _cleanup_halted_subscriptions() -> dict:
    """Async implementation of halted subscription cleanup."""
    from datetime import timezone

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.constants import PlanTier
    from app.models.subscription import Subscription
    from app.models.workspace import Workspace

    engine = create_async_engine(settings.database_url)
    async_session = sessionmaker(engine, class_=__import__("sqlalchemy.ext.asyncio", fromlist=["AsyncSession"]).AsyncSession, expire_on_commit=False)  # type: ignore[call-overload]

    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    affected: list[dict] = []

    async with async_session() as session:
        # Find subscriptions that have been halted for >7 days
        result = await session.execute(
            select(Subscription).where(
                Subscription.status == "halted",
                Subscription.updated_at <= cutoff,
            )
        )
        halted_subs = result.scalars().all()

        for sub in halted_subs:
            workspace_result = await session.execute(
                select(Workspace).where(Workspace.id == sub.workspace_id)
            )
            workspace = workspace_result.scalar_one_or_none()

            if workspace and workspace.plan != PlanTier.FREE.value:
                workspace.plan = PlanTier.FREE.value
                workspace.plan_updated_at = datetime.now(UTC)
                session.add(workspace)

            sub.status = "cancelled"
            sub.cancelled_at = datetime.now(UTC)
            session.add(sub)

            affected.append(
                {
                    "workspace_id": sub.workspace_id,
                    "subscription_id": sub.provider_subscription_id,
                    "halted_since": sub.updated_at.isoformat() if sub.updated_at else None,
                }
            )

        await session.commit()

    await engine.dispose()

    return {
        "workspaces_downgraded": len(affected),
        "workspaces": affected,
        "processed_at": datetime.now(UTC).isoformat(),
    }
