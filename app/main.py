"""FastAPI application factory and configuration."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.middleware.auth import AuthMiddleware
from app.api.middleware.cors import setup_cors
from app.api.middleware.error_handler import ErrorHandlerMiddleware
from app.api.middleware.logging import RequestLoggingMiddleware
from app.api.middleware.rate_limit import RateLimitMiddleware
from app.api.middleware.request_id import RequestIDMiddleware
from app.api.v1.alerts import router as alerts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.billing import router as billing_router
from app.api.v1.guardrails import router as guardrails_router
from app.api.v1.fallback import router as fallback_router
from app.api.v1.routing import router as routing_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.health import router as health_router
from app.api.v1.keys import router as keys_router
from app.api.v1.logs import router as logs_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.onboarding import router as onboarding_router
from app.api.v1.recommendations import router as recommendations_router
from app.api.v1.settings import router as settings_router
from app.api.v1.team import router as team_router
from app.api.v1.usage import router as usage_router
from app.api.v1.webhooks import router as webhooks_router
from app.api.v1.workspaces import router as workspaces_router
from app.api.v1.forecasting import router as forecasting_router
from app.api.v1.comparison import router as comparison_router
from app.api.v1.cost_allocation import router as cost_allocation_router
from app.api.v1.agent_runs import router as agent_runs_router
from app.api.v1.routing_presets import router as routing_presets_router
from app.api.v1.internal.pricing_registry import router as internal_pricing_router
from app.api.v1.internal.pii import router as internal_pii_router
from app.api.v1.internal.guardrails import router as internal_guardrails_router
from app.api.v1.pii_rules import router as pii_rules_router
from app.api.v1.pricing_admin import router as pricing_admin_router
from app.api.v1.telemetry import router as telemetry_router
from app.api.v1.developer import router as developer_router
import sentry_sdk

from app.config import settings
from app.core.clickhouse import close_clickhouse, init_clickhouse
from app.core.database import close_db, init_db
from app.core.db_utils import fix_sequences
from app.core.redis import close_redis, init_redis

sentry_sdk.init(
    dsn="https://1782131c04822fcb8aaf8af20d70d14d@o4511081174466560.ingest.us.sentry.io/4511089634050048",
    environment=settings.environment,
    release="preto-api@0.1.0",
    send_default_pii=True,
    enable_logs=True,
    traces_sample_rate=0.1 if settings.is_production else 1.0,
    profile_session_sample_rate=0.1 if settings.is_production else 1.0,
    profile_lifecycle="trace",
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Manage application lifespan (startup/shutdown).

    Args:
        app: FastAPI application instance

    Yields:
        None
    """
    # Startup
    print("🚀 Starting Preto API...")

    # Initialize database connections
    try:
        await init_db()
        print("✓ PostgreSQL connected")

        # Fix sequences to prevent IntegrityError
        await fix_sequences()
        print("✓ Database sequences synchronized")
    except Exception as e:
        print(f"✗ PostgreSQL connection failed: {e}")

    try:
        await init_clickhouse()
        print("✓ ClickHouse connected")
    except Exception as e:
        print(f"✗ ClickHouse connection failed: {e}")

    try:
        await init_redis()
        print("✓ Redis connected")
    except Exception as e:
        print(f"✗ Redis connection failed: {e}")

    try:
        from app.services.pii_service import init_pii_service
        init_pii_service(ocr_engine=settings.preto_pii_ocr_engine)
        print("✓ PII service initialised")
    except Exception as e:
        print(f"✗ PII service init failed (non-fatal): {e}")

    print(f"✓ Environment: {settings.environment}")
    print(f"✓ Debug mode: {settings.debug}")
    print("🎉 Preto API started successfully!")

    yield

    # Shutdown
    print("🛑 Shutting down Preto API...")
    await close_db()
    await close_clickhouse()
    await close_redis()
    print("✓ All connections closed")


def create_app() -> FastAPI:
    """
    Create and configure FastAPI application.

    Returns:
        Configured FastAPI application
    """
    app = FastAPI(
        title="Preto API",
        description="LLM Cost Optimization & Analytics Backend",
        version="0.1.0",
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
        lifespan=lifespan,
    )

    # Setup CORS middleware (Gap #18)
    setup_cors(app)

    # Add middleware (order matters - first added = outermost layer)
    app.add_middleware(ErrorHandlerMiddleware)  # Error handling (outermost)
    app.add_middleware(RequestLoggingMiddleware)  # Logging (Gap #19)
    app.add_middleware(RateLimitMiddleware)  # Rate limiting
    app.add_middleware(RequestIDMiddleware)  # Request ID tracking
    app.add_middleware(AuthMiddleware)  # Security headers

    # Include routers
    app.include_router(health_router, prefix=settings.api_prefix)
    app.include_router(auth_router, prefix=settings.api_prefix)  # Authentication routes
    app.include_router(onboarding_router, prefix=settings.api_prefix)  # Onboarding with first request polling
    app.include_router(dashboard_router, prefix=settings.api_prefix)  # Dashboard
    app.include_router(usage_router, prefix=settings.api_prefix)  # Usage Explorer (Gap #1)
    app.include_router(recommendations_router, prefix=settings.api_prefix)  # Recommendations
    app.include_router(notifications_router, prefix=settings.api_prefix)  # Notification bell (Gap #4)
    app.include_router(alerts_router, prefix=settings.api_prefix)  # Alerts with plan tier enforcement (Gap #15)
    app.include_router(logs_router, prefix=settings.api_prefix)  # Request logs with privacy
    app.include_router(keys_router, prefix=settings.api_prefix)  # API keys with AES-256 (Gap #11)
    app.include_router(team_router, prefix=settings.api_prefix)  # Team with shareable links (Gap #9)
    app.include_router(settings_router, prefix=settings.api_prefix)  # Settings with data export (Gaps #3, #5)
    app.include_router(workspaces_router, prefix=settings.api_prefix)  # Workspaces with deletion (Gap #2)
    app.include_router(billing_router, prefix=settings.api_prefix)  # Stripe billing with webhooks
    app.include_router(routing_router, prefix=settings.api_prefix)  # Auto-routing configuration (Phase 1)
    app.include_router(fallback_router, prefix=settings.api_prefix)  # Fallback routing config (Gap 4)
    app.include_router(guardrails_router, prefix=settings.api_prefix)  # PII masking & guardrails (WS11)
    app.include_router(webhooks_router, prefix=settings.api_prefix)  # Webhook integrations (WS5)
    app.include_router(forecasting_router, prefix=settings.api_prefix)  # Predictive cost forecasting (WS1)
    app.include_router(comparison_router, prefix=settings.api_prefix)  # Cross-provider cost comparison (WS2)
    app.include_router(cost_allocation_router, prefix=settings.api_prefix)  # Cost allocation & chargeback (WS6)
    app.include_router(agent_runs_router, prefix=settings.api_prefix)  # Agent run tracking (Phase 2 ICP)
    app.include_router(routing_presets_router, prefix=settings.api_prefix)  # Routing presets (Phase 2 ICP)
    app.include_router(pii_rules_router, prefix=settings.api_prefix)  # PII rules CRUD + audit (Phase 3.1)
    # Internal routes — no api_prefix (served at /internal/*)
    app.include_router(internal_pricing_router)
    app.include_router(internal_pii_router)  # /internal/pii/*
    app.include_router(internal_guardrails_router)  # /internal/guardrails/*
    app.include_router(pricing_admin_router, prefix=settings.api_prefix)
    app.include_router(telemetry_router, prefix=settings.api_prefix)   # Daemon telemetry ingest
    app.include_router(developer_router, prefix=settings.api_prefix)   # Developer intelligence UI

    # Root endpoint
    @app.get("/")
    async def root() -> dict[str, str]:
        """Root endpoint."""
        return {
            "name": "Preto API",
            "version": "0.1.0",
            "docs": f"{settings.api_prefix}/docs" if settings.debug else "disabled",
        }

    return app


# Create app instance
app = create_app()
