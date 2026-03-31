"""
Internal pricing registry endpoint — consumed by preto-proxy.

No authentication required. Security is enforced at the network level
(VPC internal DNS; this path is never exposed to the public internet).

Supports ETag-based conditional GET so preto-proxy can poll every 5 minutes
with minimal overhead: if nothing changed the response is 304 Not Modified
with zero body transfer.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from fastapi import Depends

from app.repositories.pricing_registry_repo import PricingRegistryRepo
from app.schemas.pricing import (
    GLOBAL_DEFAULT,
    PROVIDER_DEFAULTS,
    PricingRegistryEntryOut,
    PricingRegistryResponse,
    PricingRegistryStats,
    PricingSyncLogOut,
)

router = APIRouter(prefix="/internal/pricing-registry", tags=["internal"])


def _build_response(
    entries: list[dict],
    etag: str,
) -> PricingRegistryResponse:
    return PricingRegistryResponse(
        entries=[PricingRegistryEntryOut(**e) for e in entries],
        etag=etag,
        generated_at=datetime.now(UTC),
        total_count=len(entries),
        provider_defaults=PROVIDER_DEFAULTS,
        global_default=GLOBAL_DEFAULT,
    )


@router.get("", response_model=PricingRegistryResponse)
async def get_pricing_registry(
    if_none_match: str | None = Header(None, alias="If-None-Match"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """
    Return the full merged pricing table (registry + overrides).

    preto-proxy sends the current ETag as If-None-Match.
    Returns 304 Not Modified when nothing has changed, saving bandwidth.
    """
    repo = PricingRegistryRepo()
    current_etag = await repo.get_etag(db)

    # Strip surrounding quotes if present (RFC 7232 format: `"abc123"`)
    client_etag = (if_none_match or "").strip('"')
    if client_etag and client_etag == current_etag:
        return Response(
            status_code=304,
            headers={"ETag": f'"{current_etag}"'},
        )

    entries = await repo.get_all_effective(db)
    payload = _build_response(entries, current_etag)

    return JSONResponse(
        content=payload.model_dump(mode="json"),
        headers={
            "ETag": f'"{current_etag}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/stats", response_model=PricingRegistryStats)
async def get_pricing_stats(
    db: AsyncSession = Depends(get_db),
) -> PricingRegistryStats:
    """Health check — model counts and last sync status."""
    repo = PricingRegistryRepo()

    entries = await repo.get_all_effective(db)
    active_overrides = await repo.list_overrides(db)
    last_sync = await repo.get_last_sync(db, "litellm_sync")
    last_validation = await repo.get_last_sync(db, "openrouter_validation")

    return PricingRegistryStats(
        total_models=len(entries),
        active_overrides=len(active_overrides),
        last_sync=PricingSyncLogOut.model_validate(last_sync) if last_sync else None,
        last_validation=PricingSyncLogOut.model_validate(last_validation) if last_validation else None,
    )
