"""Celery tasks for dynamic pricing registry sync and validation."""

from __future__ import annotations

import asyncio
import logging

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.workers.pricing_tasks.sync_litellm_pricing_task",
    autoretry_for=(Exception,),
    retry_backoff=60,          # first retry after 60s, then 120s, 240s
    retry_backoff_max=600,     # cap at 10 minutes
    retry_kwargs={"max_retries": 3},
)
def sync_litellm_pricing_task() -> dict:
    """
    Full sync from LiteLLM GitHub JSON.
    Scheduled daily at 03:15 UTC via Celery Beat.
    Also triggered on demand via POST /api/v1/admin/pricing/sync.
    """
    return asyncio.run(_sync_litellm())


async def _sync_litellm() -> dict:
    from app.repositories.pricing_registry_repo import PricingRegistryRepo
    from app.services.pricing_sync import PricingSyncService
    from app.workers.db import worker_session

    async with worker_session() as db:
        service = PricingSyncService(repo=PricingRegistryRepo())
        log = await service.sync_from_litellm(db)
        return {
            "log_id": log.id,
            "status": log.status,
            "models_added": log.models_added,
            "models_updated": log.models_updated,
            "models_unchanged": log.models_unchanged,
            "finished_at": log.finished_at.isoformat() if log.finished_at else None,
        }


@celery_app.task(name="app.workers.pricing_tasks.validate_openrouter_pricing_task")
def validate_openrouter_pricing_task() -> dict:
    """
    Cross-validate registry prices against OpenRouter live catalog.
    Logs discrepancies but never auto-corrects.
    Scheduled every 6 hours via Celery Beat.
    """
    return asyncio.run(_validate_openrouter())


async def _validate_openrouter() -> dict:
    from app.repositories.pricing_registry_repo import PricingRegistryRepo
    from app.services.pricing_sync import PricingSyncService
    from app.workers.db import worker_session

    async with worker_session() as db:
        service = PricingSyncService(repo=PricingRegistryRepo())
        log = await service.validate_against_openrouter(db)
        return {
            "log_id": log.id,
            "status": log.status,
            "error_message": log.error_message,
            "finished_at": log.finished_at.isoformat() if log.finished_at else None,
        }
