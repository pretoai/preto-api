"""Weekly developer digest generation task (Monday 06:00 UTC).

Fans out one subtask per developer who has digest_enabled=True.
Each subtask calls WeeklyDigestService.generate_and_store() for the
previous week (Sunday → Saturday, ending yesterday).
"""

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Format helpers
# ---------------------------------------------------------------------------

def _fmt_tokens(n: int) -> str:
    """Format token count as human-readable string."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return str(n)


def _wow_arrow(pct: Decimal | None) -> str:
    if pct is None:
        return "→"
    v = float(pct)
    if v <= -1:
        return "↓"
    if v >= 1:
        return "↑"
    return "→"


def _wow_label(pct: Decimal | None) -> str:
    if pct is None:
        return "no prior data"
    v = float(pct)
    direction = "up" if v > 0 else "down"
    return f"{direction} {abs(v):.0f}%"


def _wow_color(pct: Decimal | None) -> str:
    """Green when cost goes down, red when it goes up, gray for flat."""
    if pct is None:
        return "#6b7280"
    v = float(pct)
    if v <= -1:
        return "#16a34a"   # green — cost down
    if v >= 1:
        return "#dc2626"   # red — cost up
    return "#6b7280"       # gray — flat


def _gen_unsub_token(user_id: int) -> str:
    from app.core.security import generate_unsubscribe_token
    return generate_unsubscribe_token(user_id)


# ---------------------------------------------------------------------------
# Celery tasks
# ---------------------------------------------------------------------------

@celery_app.task(
    name="app.workers.tasks.weekly_digest_task.generate_weekly_dev_digests_task",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
)
def generate_weekly_dev_digests_task(self) -> dict:
    """Dispatcher: find developers with digest_enabled and fan out subtasks."""
    return asyncio.run(_dispatch_digest_tasks())


@celery_app.task(
    name="app.workers.tasks.weekly_digest_task.generate_weekly_digest_for_developer",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
    soft_time_limit=120,
    time_limit=180,
)
def generate_weekly_digest_for_developer(
    self, workspace_id: int, user_id: int, week_start_iso: str
) -> dict:
    """Generate and store the weekly digest for one developer."""
    return asyncio.run(
        _build_digest(workspace_id, user_id, date.fromisoformat(week_start_iso))
    )


async def _dispatch_digest_tasks() -> dict:
    """Load all digest-enabled developer profiles and fan out per-developer tasks."""
    from sqlalchemy import select

    from app.models.developer_profile import DeveloperProfile
    from app.workers.db import worker_session

    # Target: the week that ended last Sunday (i.e. Monday = today - 7 days)
    today = datetime.now(UTC).date()
    week_start = today - timedelta(days=today.weekday() + 7)  # previous Monday

    dispatched = 0
    async with worker_session() as db:
        result = await db.execute(
            select(DeveloperProfile.workspace_id, DeveloperProfile.user_id).where(
                DeveloperProfile.digest_enabled == True  # noqa: E712
            )
        )
        pairs = result.all()

    for workspace_id, user_id in pairs:
        generate_weekly_digest_for_developer.delay(
            workspace_id, user_id, week_start.isoformat()
        )
        dispatched += 1

    return {
        "status": "dispatched",
        "developers_dispatched": dispatched,
        "week_start": week_start.isoformat(),
        "dispatched_at": datetime.now(UTC).isoformat(),
    }


async def _build_digest(
    workspace_id: int, user_id: int, week_start: date
) -> dict:
    """Build, persist, email, and notify for one developer's weekly digest."""
    from sqlalchemy import select, update

    from app.models.alert_event import AlertEvent
    from app.models.user import User
    from app.models.weekly_digest import WeeklyDigest
    from app.services.email_service import EmailService
    from app.services.weekly_digest_service import WeeklyDigestService
    from app.workers.db import worker_session

    try:
        # Step 1: Generate and store the digest
        async with worker_session() as db:
            svc = WeeklyDigestService(db)
            digest = await svc.generate_and_store(
                workspace_id=workspace_id,
                user_id=user_id,
                week_start=week_start,
            )
            await db.commit()
            # Capture values before session closes
            digest_id = digest.id
            total_sessions = digest.total_sessions
            total_tokens = int(digest.total_tokens)
            total_cost_usd = float(digest.total_cost_usd)
            wow_change_pct = digest.wow_change_pct
            tool_breakdown = list(digest.tool_breakdown) if digest.tool_breakdown else []
            top_recommendations = list(digest.top_recommendations) if digest.top_recommendations else []

        # Step 2: Fetch user email
        async with worker_session() as db:
            result = await db.execute(select(User).where(User.id == user_id))
            user = result.scalar_one_or_none()

        if user and user.email and total_sessions >= 5:
            week_end = week_start + timedelta(days=6)
            template_data = {
                "week_label": (
                    f"{week_start.strftime('%b %-d')} – {week_end.strftime('%b %-d')}"
                ),
                "session_count": total_sessions,
                "tokens_formatted": _fmt_tokens(total_tokens),
                "cost_label": f"${total_cost_usd:.2f}",
                "avg_score": None,
                "cache_rate_pct": 0,
                "wow_arrow": _wow_arrow(wow_change_pct),
                "wow_label": _wow_label(wow_change_pct),
                "wow_color": _wow_color(wow_change_pct),
                "tool_rows": [
                    {**row, "tokens_formatted": _fmt_tokens(int(row.get("tokens", 0)))}
                    for row in tool_breakdown[:5]
                ],
                "rec_rows": top_recommendations[:3],
                "extra_rec_count": max(0, len(top_recommendations) - 3),
                "quota_exhausting": False,
                "days_until_exhaustion": None,
                "exhaust_date": None,
                "tokens_remaining": None,
                "dashboard_url": "https://app.preto.ai/developer",
                "unsubscribe_url": (
                    f"https://app.preto.ai/api/v1/notifications/unsubscribe/"
                    f"{_gen_unsub_token(user_id)}"
                ),
            }

            # Step 3: Send email
            try:
                email_svc = EmailService()
                await email_svc.send_weekly_digest_email(
                    user.email,
                    user.email.split("@")[0],
                    template_data,
                )
                # Mark email as sent
                async with worker_session() as db:
                    await db.execute(
                        update(WeeklyDigest)
                        .where(WeeklyDigest.id == digest_id)
                        .values(email_sent=True, email_sent_at=datetime.now(UTC))
                    )
                    await db.commit()
            except Exception as email_exc:
                logger.error(
                    "Failed to send weekly digest email ws=%s user=%s: %s",
                    workspace_id,
                    user_id,
                    email_exc,
                )
                # Non-fatal — digest is stored, continue to notifications

            # Step 4: Create in-app notifications
            async with worker_session() as db:
                # Weekly digest notification
                digest_event = AlertEvent(
                    workspace_id=workspace_id,
                    type="weekly_digest",
                    severity="info",
                    title=f"Weekly digest: {total_sessions} sessions",
                    message=(
                        f"Your weekly summary is ready"
                        f"{' — ' + _wow_label(wow_change_pct) + ' vs last week' if wow_change_pct is not None else ''}."
                    ),
                    event_data={"digest_id": digest_id, "week_start": week_start.isoformat()},
                    channels_notified=["email", "in_app"],
                )
                db.add(digest_event)

                # Score change notification
                if wow_change_pct is not None:
                    wow_val = float(wow_change_pct)
                    if wow_val <= -10:
                        db.add(AlertEvent(
                            workspace_id=workspace_id,
                            type="score_improved",
                            severity="info",
                            title="Efficiency improving this week",
                            message=f"Cost is down {abs(wow_val):.0f}% vs last week.",
                            event_data={"wow_change_pct": wow_val},
                            channels_notified=["in_app"],
                        ))
                    elif wow_val >= 10:
                        db.add(AlertEvent(
                            workspace_id=workspace_id,
                            type="score_declined",
                            severity="warning",
                            title="Costs up this week — check your sessions",
                            message=f"Cost rose {wow_val:.0f}% vs last week.",
                            event_data={"wow_change_pct": wow_val},
                            channels_notified=["in_app"],
                        ))

                await db.commit()

        return {
            "workspace_id": workspace_id,
            "user_id": user_id,
            "digest_id": digest_id,
            "week_start": week_start.isoformat(),
            "generated_at": datetime.now(UTC).isoformat(),
        }

    except Exception as e:
        logger.error(
            "Failed to build digest ws=%s user=%s week=%s: %s",
            workspace_id,
            user_id,
            week_start,
            e,
        )
        raise
