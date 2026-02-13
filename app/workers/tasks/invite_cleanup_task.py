"""Invite cleanup task (nightly)."""

import asyncio
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.invite_cleanup_task.cleanup_expired_invites_task")
def cleanup_expired_invites_task() -> dict:
    """
    Clean up expired invites (nightly at 01:00 UTC).

    Marks expired invites as 'expired' and deactivates expired invite links.

    Returns:
        Dict with cleanup stats
    """
    return asyncio.run(_cleanup_expired_invites())


async def _cleanup_expired_invites() -> dict:
    """Async implementation of invite cleanup."""
    # Create async engine
    engine = create_async_engine(settings.database_url)

    async with engine.begin() as conn:
        now = datetime.now(timezone.utc)

        # Mark expired email invites
        result = await conn.execute(
            """
            UPDATE invites
            SET status = 'expired'
            WHERE expires_at < %(now)s
              AND status = 'pending'
            """,
            {"now": now},
        )
        email_invites_expired = result.rowcount

        # Deactivate expired invite links (Gap #9)
        result = await conn.execute(
            """
            UPDATE invite_links
            SET is_active = false
            WHERE expires_at < %(now)s
              AND is_active = true
            """,
            {"now": now},
        )
        invite_links_expired = result.rowcount

        # Deactivate maxed-out invite links
        result = await conn.execute(
            """
            UPDATE invite_links
            SET is_active = false
            WHERE max_uses IS NOT NULL
              AND used_count >= max_uses
              AND is_active = true
            """
        )
        invite_links_maxed = result.rowcount

    await engine.dispose()

    return {
        "email_invites_expired": email_invites_expired,
        "invite_links_expired": invite_links_expired,
        "invite_links_maxed": invite_links_maxed,
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
