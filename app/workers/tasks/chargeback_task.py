"""Monthly chargeback report task — runs on the 1st of each month at 08:00 UTC."""

import asyncio
import logging
from datetime import UTC, date, datetime
from typing import Any

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

BUSINESS_TIER_PLANS = {"business", "scale", "enterprise"}


@celery_app.task(name="app.workers.tasks.chargeback_task.monthly_chargeback_report_task")
def monthly_chargeback_report_task() -> dict:
    """
    Send monthly chargeback reports to Business+ workspaces.

    Runs on the 1st of each month at 08:00 UTC. Generates a PDF cost
    allocation report for the previous month and emails it to the workspace
    owner.
    """
    return asyncio.run(_send_monthly_chargeback_reports())


async def _send_monthly_chargeback_reports() -> dict:
    """Async implementation."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import settings
    from app.models.subscription import Subscription
    from app.models.workspace import Workspace
    from app.services.cost_allocation_service import CostAllocationService

    now = datetime.now(UTC)
    # Report covers the previous month
    if now.month == 1:
        report_year, report_month = now.year - 1, 12
    else:
        report_year, report_month = now.year, now.month - 1

    start_date = date(report_year, report_month, 1)
    import calendar
    last_day = calendar.monthrange(report_year, report_month)[1]
    end_date = date(report_year, report_month, last_day)

    engine = create_async_engine(settings.database_url)
    sent = 0
    skipped = 0

    async with engine.begin() as conn:
        # Fetch workspaces with Business+ subscriptions
        result = await conn.execute(
            select(Workspace, Subscription)
            .join(Subscription, Subscription.workspace_id == Workspace.id, isouter=True)
            .where(Workspace.weekly_report_email.isnot(None))
        )
        rows = result.all()

        allocation_service = CostAllocationService()

        for ws, sub in rows:
            try:
                plan = getattr(sub, "plan_id", "free") or "free"
                if plan.lower() not in BUSINESS_TIER_PLANS:
                    skipped += 1
                    continue

                pdf_bytes = await allocation_service.generate_chargeback_pdf(
                    ws.id, start_date, end_date
                )

                # Send via email task
                from app.workers.tasks.email_task import send_email_task
                month_label = start_date.strftime("%B %Y")
                send_email_task.delay(
                    to=ws.weekly_report_email,
                    subject=f"Preto.ai — {month_label} Cost Allocation Report",
                    body=(
                        f"Hi,\n\nPlease find attached the {month_label} cost allocation "
                        f"(chargeback) report for your workspace '{ws.name}'.\n\n"
                        "Log in to https://app.preto.ai/cost-allocation for interactive drill-down.\n\n"
                        "The Preto.ai Team"
                    ),
                    attachment_bytes=pdf_bytes,
                    attachment_name=f"preto-chargeback-{report_year}-{report_month:02d}.pdf",
                    attachment_content_type="application/pdf",
                )
                sent += 1

            except Exception as e:
                logger.error("Chargeback report failed for workspace %s: %s", ws.id, e)

    return {
        "sent": sent,
        "skipped": skipped,
        "report_month": f"{report_year}-{report_month:02d}",
        "run_at": now.isoformat(),
    }
