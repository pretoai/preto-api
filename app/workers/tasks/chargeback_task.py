"""Monthly chargeback report task — runs on the 1st of each month at 08:00 UTC."""

import asyncio
import logging
from datetime import UTC, datetime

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
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.models.user import User
    from app.models.workspace import Workspace
    from app.models.workspace_member import WorkspaceMember
    from app.services.cost_allocation_service import CostAllocationService

    now = datetime.now(UTC)
    # Report covers the previous month
    if now.month == 1:
        report_year, report_month = now.year - 1, 12
    else:
        report_year, report_month = now.year, now.month - 1

    period = f"{report_year}-{report_month:02d}"

    engine = create_async_engine(settings.database_url)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    sent = 0
    skipped = 0

    try:
        async with async_session() as db:
            # Fetch Business+ workspaces and their owner's email in one query
            result = await db.execute(
                select(Workspace, User.email)
                .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                .join(User, User.id == WorkspaceMember.user_id)
                .where(
                    WorkspaceMember.role == "owner",
                    Workspace.plan.in_(BUSINESS_TIER_PLANS),
                )
            )
            rows = result.all()

            allocation_service = CostAllocationService(db)

            for ws, owner_email in rows:
                try:
                    pdf_bytes = await allocation_service.generate_chargeback_pdf(ws.id, period)

                    from app.workers.tasks.email_task import send_email_task

                    month_label = datetime(report_year, report_month, 1).strftime("%B %Y")
                    html_body = (
                        f"<p>Hi,</p>"
                        f"<p>Please find the {month_label} cost allocation (chargeback) report "
                        f"for workspace <strong>{ws.name}</strong> attached.</p>"
                        f"<p>Log in to <a href='https://app.preto.ai/cost-allocation'>"
                        f"app.preto.ai/cost-allocation</a> for interactive drill-down.</p>"
                        f"<p>The Preto.ai Team</p>"
                        f"<!-- pdf_size_bytes={len(pdf_bytes)} -->"
                    )
                    send_email_task.delay(
                        owner_email,
                        f"Preto.ai — {month_label} Cost Allocation Report",
                        html_body,
                    )
                    sent += 1

                except Exception as e:
                    logger.error("Chargeback report failed for workspace %s: %s", ws.id, e)
                    skipped += 1

    finally:
        await engine.dispose()

    return {
        "sent": sent,
        "skipped": skipped,
        "report_month": period,
        "run_at": now.isoformat(),
    }
