"""Health check endpoint."""

import time
from datetime import datetime, timezone

from fastapi import APIRouter
from sqlalchemy import text

from app.core.clickhouse import get_clickhouse_client
from app.core.database import get_db_context
from app.core.redis import get_redis
from app.schemas.health import HealthResponse, ServiceStatus

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    Check health of all service dependencies.

    Returns:
        HealthResponse with status of PostgreSQL, ClickHouse, and Redis
    """
    services: dict[str, ServiceStatus] = {}
    overall_status = "healthy"

    # Check PostgreSQL
    try:
        start = time.time()
        async with get_db_context() as db:
            await db.execute(text("SELECT 1"))
        latency = (time.time() - start) * 1000
        services["postgresql"] = ServiceStatus(status="healthy", latency_ms=latency)
    except Exception as e:
        services["postgresql"] = ServiceStatus(status="unhealthy", error=str(e))
        overall_status = "unhealthy"

    # Check ClickHouse
    try:
        start = time.time()
        client = get_clickhouse_client()
        client.command("SELECT 1")
        latency = (time.time() - start) * 1000
        services["clickhouse"] = ServiceStatus(status="healthy", latency_ms=latency)
    except Exception as e:
        services["clickhouse"] = ServiceStatus(status="unhealthy", error=str(e))
        overall_status = "unhealthy"

    # Check Redis
    try:
        start = time.time()
        redis = await get_redis()
        await redis.ping()
        latency = (time.time() - start) * 1000
        services["redis"] = ServiceStatus(status="healthy", latency_ms=latency)
    except Exception as e:
        services["redis"] = ServiceStatus(status="unhealthy", error=str(e))
        overall_status = "unhealthy"

    return HealthResponse(
        status=overall_status,
        timestamp=datetime.now(timezone.utc),
        services=services,
    )
