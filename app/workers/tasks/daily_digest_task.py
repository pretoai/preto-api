"""Daily Slack digest — summarises the last 24 h across all Celery jobs.

Runs every day at 07:00 UTC (after forecasts + predictive alerts have fired).
Sends one Block Kit message per workspace that has a Slack webhook configured.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.daily_digest_task.send_daily_digest_task")
def send_daily_digest_task() -> dict:
    """Send daily Slack digest for every workspace with a webhook configured."""
    return asyncio.run(_send_digests())


async def _send_digests() -> dict:
    import httpx
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.core.clickhouse import get_clickhouse_client
    from app.models.alert_event import AlertEvent
    from app.models.recommendation import Recommendation
    from app.models.workspace import Workspace

    now = datetime.now(UTC)
    since = now - timedelta(hours=24)
    sent = 0
    skipped = 0

    engine = create_async_engine(settings.database_url)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session() as db:
            ws_result = await db.execute(select(Workspace).where(Workspace.is_active.is_(True)))
            workspaces = ws_result.scalars().all()

            # Try ClickHouse once — used for spend data across all workspaces
            ch_spend: dict[int, float] = {}
            try:
                ch = get_clickhouse_client()
                rows = ch.query(
                    """
                    SELECT workspace_id,
                           sumIf(cost_usd, toStartOfMonth(created_at) = toStartOfMonth(now())) AS mtd_spend
                    FROM llm_requests
                    WHERE created_at >= toStartOfMonth(now())
                    GROUP BY workspace_id
                    """,
                ).result_rows
                ch_spend = {int(r[0]): float(r[1]) for r in rows}
            except Exception as e:
                logger.warning("ClickHouse unavailable for daily digest: %s", e)

            async with httpx.AsyncClient(timeout=10.0) as http:
                for ws in workspaces:
                    try:
                        # Read webhook URL from Redis integrations config
                        webhook_url = await _get_webhook_url(settings.redis_url, ws.id)
                        if not webhook_url:
                            skipped += 1
                            continue

                        # --- Stats from PostgreSQL ---
                        # Alert events in last 24 h
                        alert_result = await db.execute(
                            select(AlertEvent.type, AlertEvent.severity, func.count().label("n"))
                            .where(
                                AlertEvent.workspace_id == ws.id,
                                AlertEvent.created_at >= since,
                            )
                            .group_by(AlertEvent.type, AlertEvent.severity)
                        )
                        alert_rows = alert_result.all()

                        # New recommendations in last 24 h
                        rec_result = await db.execute(
                            select(
                                func.count().label("n"),
                                func.coalesce(
                                    func.sum(Recommendation.estimated_savings_cents_monthly), 0
                                ).label("savings"),
                            ).where(
                                Recommendation.workspace_id == ws.id,
                                Recommendation.created_at >= since,
                            )
                        )
                        rec_row = rec_result.one()
                        new_recs: int = rec_row.n or 0
                        new_savings_cents: int = rec_row.savings or 0

                        # --- Build Block Kit payload ---
                        payload = _build_digest_payload(
                            ws_name=ws.name,
                            now=now,
                            alert_rows=[(r.type, r.severity, r.n) for r in alert_rows],
                            new_recs=new_recs,
                            new_savings_cents=new_savings_cents,
                            mtd_spend=ch_spend.get(ws.id),
                            budget_cap=ws.monthly_spend_cap,
                        )

                        resp = await http.post(webhook_url, json=payload)
                        if resp.status_code == 200:
                            sent += 1
                        else:
                            logger.warning(
                                "Slack digest returned %s for workspace %s", resp.status_code, ws.id
                            )
                            skipped += 1

                    except Exception as e:
                        logger.error("Daily digest failed for workspace %s: %s", ws.id, e)
                        skipped += 1

    finally:
        await engine.dispose()

    return {"sent": sent, "skipped": skipped, "run_at": now.isoformat()}


async def _get_webhook_url(redis_url: str, workspace_id: int) -> str | None:
    """Read slack_webhook_url from the workspace integrations config in Redis."""
    import redis.asyncio as aioredis

    r = aioredis.from_url(redis_url, decode_responses=True)
    try:
        key = f"ws:{workspace_id}:integrations_config"
        raw = await r.get(key)
        if not raw:
            return None
        config = json.loads(raw)
        return config.get("slack_webhook_url") or None
    except Exception:
        return None
    finally:
        await r.aclose()


def _build_digest_payload(
    *,
    ws_name: str,
    now: datetime,
    alert_rows: list[tuple[str, str, int]],
    new_recs: int,
    new_savings_cents: int,
    mtd_spend: float | None,
    budget_cap: float | None,
) -> dict:
    """Build a Slack Block Kit daily digest message."""
    date_str = now.strftime("%A, %B %-d")

    total_alerts = sum(n for _, _, n in alert_rows)
    critical_alerts = sum(n for _, sev, n in alert_rows if sev == "critical")
    warning_alerts = sum(n for _, sev, n in alert_rows if sev == "warning")

    # Alert summary line
    if total_alerts == 0:
        alert_line = ":white_check_mark: No alerts fired in the last 24 h"
    else:
        parts = []
        if critical_alerts:
            parts.append(f":rotating_light: {critical_alerts} critical")
        if warning_alerts:
            parts.append(f":warning: {warning_alerts} warning")
        other = total_alerts - critical_alerts - warning_alerts
        if other:
            parts.append(f":information_source: {other} info")
        alert_line = "  |  ".join(parts)

    # Alert type breakdown (top 5 by count)
    sorted_alerts = sorted(alert_rows, key=lambda r: r[2], reverse=True)[:5]
    alert_detail = "\n".join(
        f"• `{atype.replace('_', ' ').title()}` — {n}" for atype, _, n in sorted_alerts
    )

    # Recommendations
    if new_recs == 0:
        rec_line = ":mag: No new recommendations"
    else:
        savings_str = f"${new_savings_cents / 100:,.0f}/mo"
        rec_line = f":bulb: *{new_recs}* new recommendation{'s' if new_recs != 1 else ''} · potential savings *{savings_str}*"

    # Budget health
    budget_lines = []
    if mtd_spend is not None:
        budget_lines.append(f"• MTD spend: *${mtd_spend:,.2f}*")
        if budget_cap:
            pct = (mtd_spend / budget_cap) * 100
            bar = _progress_bar(pct)
            budget_lines.append(f"• Budget: {bar} {pct:.0f}% of ${budget_cap:,.0f} cap")

    blocks: list[dict] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f":bar_chart: Preto.ai Daily Digest — {date_str}",
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Workspace*\n{ws_name}"},
                {
                    "type": "mrkdwn",
                    "text": f"*Period*\nLast 24 h (UTC)",
                },
            ],
        },
    ]

    # Alerts section
    blocks.append(
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*:bell: Alerts*\n{alert_line}"},
        }
    )
    if alert_detail:
        blocks.append(
            {"type": "section", "text": {"type": "mrkdwn", "text": alert_detail}}
        )

    blocks.append({"type": "divider"})

    # Recommendations section
    blocks.append(
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*:bulb: Recommendations*\n{rec_line}"},
        }
    )

    # Budget section
    if budget_lines:
        blocks.append({"type": "divider"})
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*:moneybag: Budget Health*\n" + "\n".join(budget_lines),
                },
            }
        )

    # Footer
    blocks.append({"type": "divider"})
    blocks.append(
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": ":gear: Sent by Preto.ai Observe · <https://app.preto.ai|Open Dashboard>",
                }
            ],
        }
    )

    return {"blocks": blocks}


def _progress_bar(pct: float, width: int = 10) -> str:
    """Return a simple text progress bar, e.g. ▓▓▓▓▓░░░░░ 50%."""
    filled = min(int(pct / 100 * width), width)
    return "▓" * filled + "░" * (width - filled)
