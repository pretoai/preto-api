"""Invite cleanup task (nightly)."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import text

from app.workers.celery_app import celery_app
from app.workers.db import worker_session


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
    async with worker_session() as db:
        now = datetime.now(UTC)

        # Mark expired email invites
        result = await db.execute(
            text(
                "UPDATE invites"
                " SET status = 'expired'"
                " WHERE expires_at < :now"
                " AND status = 'pending'"
            ),
            {"now": now},
        )
        email_invites_expired = result.rowcount

        # Deactivate expired invite links (Gap #9)
        result = await db.execute(
            text(
                "UPDATE invite_links"
                " SET is_active = false"
                " WHERE expires_at < :now"
                " AND is_active = true"
            ),
            {"now": now},
        )
        invite_links_expired = result.rowcount

        # Deactivate maxed-out invite links
        result = await db.execute(
            text(
                "UPDATE invite_links"
                " SET is_active = false"
                " WHERE max_uses IS NOT NULL"
                " AND used_count >= max_uses"
                " AND is_active = true"
            )
        )
        invite_links_maxed = result.rowcount

        await db.commit()

    return {
        "email_invites_expired": email_invites_expired,
        "invite_links_expired": invite_links_expired,
        "invite_links_maxed": invite_links_maxed,
        "processed_at": datetime.now(UTC).isoformat(),
    }
