"""Daily developer digest dispatch task.

Sends each developer a daily summary of their AI coding tool usage from
the prior day. Runs at 08:00 UTC via Celery Beat.

Architecture:
  send_daily_dev_digest            — dispatcher (acquires lock, fans out)
  generate_daily_digest_for_developer — per-developer subtask (retryable)
"""

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta

from app.workers.celery_app import celery_app


def _fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return str(n)


def _gen_unsub_token(user_id: int) -> str:
    from app.core.security import generate_unsubscribe_token
    return generate_unsubscribe_token(user_id)

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.workers.tasks.developer_digest_task.send_daily_dev_digest",
    bind=True,
    max_retries=1,
    default_retry_delay=300,
)
def send_daily_dev_digest(self) -> dict:
    """Dispatcher: enumerate developers with digest enabled, fan out subtasks."""
    return asyncio.run(_dispatch_daily_digests())


@celery_app.task(
    name="app.workers.tasks.developer_digest_task.generate_daily_digest_for_developer",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
    soft_time_limit=120,
    time_limit=180,
)
def generate_daily_digest_for_developer(self, workspace_id: int, user_id: int) -> dict:
    """Per-developer daily digest subtask with independent retry budget."""
    return asyncio.run(_process_daily_digest(workspace_id, user_id))


async def _dispatch_daily_digests() -> dict:
    """Acquire distributed lock, enumerate digest-enabled profiles, fan out."""
    from sqlalchemy import select

    from app.core.redis import acquire_lock, release_lock
    from app.models.developer_profile import DeveloperProfile
    from app.workers.db import worker_session

    lock_key = "lock:developer_daily_digest"
    if not await acquire_lock(lock_key, timeout=600):
        logger.warning("developer_daily_digest already running, skipping")
        return {
            "status": "skipped",
            "reason": "another instance is running",
            "skipped_at": datetime.now(UTC).isoformat(),
        }

    try:
        async with worker_session() as db:
            result = await db.execute(
                select(DeveloperProfile.workspace_id, DeveloperProfile.user_id).where(
                    DeveloperProfile.digest_enabled.is_(True)
                )
            )
            pairs = result.all()

        for workspace_id, user_id in pairs:
            generate_daily_digest_for_developer.delay(workspace_id, user_id)

        return {
            "status": "dispatched",
            "developers_dispatched": len(pairs),
            "dispatched_at": datetime.now(UTC).isoformat(),
        }
    finally:
        await release_lock(lock_key)


async def _process_daily_digest(workspace_id: int, user_id: int) -> dict:
    """Build and send a daily usage digest email for one developer."""
    from app.core.redis import get_cache, set_cache

    # Idempotency: one digest per developer per calendar day
    today_str = date.today().isoformat()
    idempotency_key = f"dev_daily_digest:ws:{workspace_id}:user:{user_id}:{today_str}"
    if await get_cache(idempotency_key):
        logger.info(
            "Daily digest already sent ws=%s user=%s date=%s, skipping",
            workspace_id,
            user_id,
            today_str,
        )
        return {
            "workspace_id": workspace_id,
            "user_id": user_id,
            "status": "skipped",
            "reason": "already sent today",
        }

    try:
        from app.core.clickhouse import execute_query
        from app.workers.db import worker_session

        yesterday_start = datetime.now(UTC).replace(
            hour=0, minute=0, second=0, microsecond=0
        ) - timedelta(days=1)
        yesterday_end = yesterday_start + timedelta(days=1)

        async with worker_session() as db:
            # Fetch yesterday's session summary from ClickHouse
            rows = execute_query(
                """
                SELECT
                    count(DISTINCT session_id)          AS sessions,
                    sum(total_tokens)                   AS total_tokens,
                    round(sum(total_cost_cents) / 100, 4) AS cost_usd,
                    sum(cache_read_tokens)              AS cache_read,
                    sum(tool_calls_count)               AS tool_calls,
                    anyLast(tool_name)                  AS primary_tool
                FROM llm_requests
                WHERE workspace_id = {ws:UInt32}
                  AND source = 'daemon'
                  AND timestamp >= {start:DateTime}
                  AND timestamp < {end:DateTime}
                """,
                {
                    "ws": workspace_id,
                    "start": yesterday_start.replace(tzinfo=None),
                    "end": yesterday_end.replace(tzinfo=None),
                },
            )

            if not rows or not rows.result_rows:
                logger.debug(
                    "No activity yesterday for ws=%s user=%s — skipping digest",
                    workspace_id,
                    user_id,
                )
                await set_cache(idempotency_key, "1", ttl=86400)
                return {
                    "workspace_id": workspace_id,
                    "user_id": user_id,
                    "status": "skipped",
                    "reason": "no activity yesterday",
                }

            row = rows.result_rows[0]
            digest_summary = {
                "date": (yesterday_start).date().isoformat(),
                "sessions": int(row[0]),
                "total_tokens": int(row[1]),
                "cost_usd": float(row[2]),
                "cache_read_tokens": int(row[3]),
                "tool_calls": int(row[4]),
                "primary_tool": row[5] or "",
            }

            # Fetch user email
            from sqlalchemy import select

            from app.models.user import User
            from app.services.email_service import EmailService
            user_result = await db.execute(select(User).where(User.id == user_id))
            user = user_result.scalar_one_or_none()

            if user and user.email:
                template_data = {
                    "date_label": yesterday_start.date().strftime("%A, %b %-d"),
                    "sessions": digest_summary["sessions"],
                    "tokens_formatted": _fmt_tokens(digest_summary["total_tokens"]),
                    "cost_label": f"${digest_summary['cost_usd']:.2f}",
                    "avg_score": None,
                    "cache_rate_pct": 0,
                    "new_rec_rows": [],
                    "poor_sessions": [],
                    "dashboard_url": "https://app.preto.ai/developer",
                    "unsubscribe_url": (
                        f"https://app.preto.ai/api/v1/notifications/unsubscribe/"
                        f"{_gen_unsub_token(user_id)}"
                    ),
                }
                try:
                    email_svc = EmailService()
                    await email_svc.send_daily_digest_email(
                        user.email,
                        user.email.split("@")[0],
                        template_data,
                    )
                except Exception as email_exc:
                    logger.error(
                        "Daily digest email failed ws=%s user=%s: %s",
                        workspace_id,
                        user_id,
                        email_exc,
                    )

            logger.info(
                "Daily digest processed ws=%s user=%s summary=%s",
                workspace_id,
                user_id,
                digest_summary,
            )

        await set_cache(idempotency_key, "1", ttl=86400)
        return {
            "workspace_id": workspace_id,
            "user_id": user_id,
            "status": "sent",
            "digest_summary": digest_summary,
            "processed_at": datetime.now(UTC).isoformat(),
        }

    except Exception as exc:
        logger.error(
            "Daily digest failed ws=%s user=%s: %s",
            workspace_id,
            user_id,
            exc,
        )
        raise
