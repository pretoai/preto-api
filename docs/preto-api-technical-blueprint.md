# Preto API — Technical Blueprint (Python / FastAPI)

**Product:** Preto.ai
**Repository:** `preto-api`
**Language:** Python 3.12+
**Framework:** FastAPI
**Last Updated:** February 13, 2026
**Companion Doc:** `preto-api-requirements.md`

---

## Table of Contents

1. [Why Python + FastAPI](#1-why-python--fastapi)
2. [Project Structure](#2-project-structure)
3. [Dependency Stack](#3-dependency-stack)
4. [Package-by-Package Breakdown](#4-package-by-package-breakdown)
5. [Configuration Management](#5-configuration-management)
6. [Authentication & Authorization](#6-authentication--authorization)
7. [Database Access Patterns](#7-database-access-patterns)
8. [Background Jobs & Scheduling](#8-background-jobs--scheduling)
9. [Recommendation Engine](#9-recommendation-engine)
10. [Alert Processing Engine](#10-alert-processing-engine)
11. [Caching Strategy](#11-caching-strategy)
12. [Email & Notifications](#12-email--notifications)
13. [Billing Integration (Stripe)](#13-billing-integration-stripe)
14. [Error Handling Strategy](#14-error-handling-strategy)
15. [Testing Strategy](#15-testing-strategy)
16. [Build & CI/CD](#16-build--cicd)
17. [Deployment](#17-deployment)
18. [Observability & Monitoring](#18-observability--monitoring)
19. [Performance Optimization](#19-performance-optimization)
20. [Development Workflow](#20-development-workflow)
21. [Migration Path — Adding Features](#21-migration-path--adding-features)

---

## 1. Why Python + FastAPI

| Factor | Why Python / FastAPI |
|---|---|
| **Domain fit** | preto-api is a CRUD-heavy, business-logic-heavy backend. Python excels here. Not a proxy — no need for Go's raw throughput. |
| **FastAPI performance** | Async Python with uvicorn handles 5,000+ req/s easily. Dashboard endpoints are read-heavy with simple queries — more than sufficient. |
| **SQLAlchemy ecosystem** | Best ORM in any language for complex relational models (users, workspaces, teams, invites, RBAC). |
| **ClickHouse client** | `clickhouse-connect` is mature and well-maintained. |
| **Pydantic** | FastAPI's native request/response validation eliminates entire classes of bugs. Every endpoint has typed input + output. |
| **Background jobs** | Celery / ARQ are production-proven for scheduled tasks (recommendation generation, alert checks, retention enforcement). |
| **Stripe SDK** | Official Python Stripe SDK is the best-maintained client across all languages. |
| **Your expertise** | You have deep Python experience. Ship faster with what you know. |
| **Data science future** | Phase 2 ML recommendations (scikit-learn, pandas) run natively. No language boundary. |
| **Hiring** | Massive Python talent pool for backend + data work. |

**What Python is NOT great for (and why it doesn't matter):**
- Raw proxy throughput → That's `preto-proxy` (Go).
- Sub-millisecond latency → Dashboard queries are 100-500ms from ClickHouse. Python's overhead is negligible.
- Memory-constrained environments → API server runs comfortably in 256-512MB.

---

## 2. Project Structure

```
preto-api/
├── app/
│   ├── __init__.py
│   ├── main.py                          # FastAPI app factory, lifespan events
│   ├── config.py                        # Settings via pydantic-settings
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── deps.py                      # Shared dependencies (get_db, get_current_user, etc.)
│   │   ├── v1/
│   │   │   ├── __init__.py
│   │   │   ├── router.py               # Aggregates all v1 routers
│   │   │   ├── auth.py                  # POST /auth/signup, /login, /refresh, etc.
│   │   │   ├── onboarding.py           # GET /onboarding/status, /verify, POST /complete
│   │   │   ├── dashboard.py            # GET /dashboard/kpis, /spend-over-time, etc.
│   │   │   ├── usage.py                # GET /usage/by-model, /by-feature, /export, etc.
│   │   │   ├── recommendations.py      # GET/POST /recommendations, /{id}/implement, etc.
│   │   │   ├── logs.py                 # GET /logs, /{request_id}, /export
│   │   │   ├── alerts.py               # CRUD /alerts, /alerts/history
│   │   │   ├── settings.py             # GET/PUT /settings/general, /privacy
│   │   │   ├── keys.py                 # CRUD /settings/keys, /settings/provider-keys
│   │   │   ├── team.py                 # CRUD /settings/team, /invite, /transfer-ownership
│   │   │   ├── billing.py              # GET /settings/billing, Stripe webhook
│   │   │   ├── workspaces.py           # GET/POST /workspaces
│   │   │   └── health.py               # GET /health
│   │   └── middleware/
│   │       ├── __init__.py
│   │       ├── auth.py                  # JWT validation middleware
│   │       ├── rate_limit.py            # Per-user rate limiting (60/min)
│   │       ├── request_id.py            # Attach request_id to every response
│   │       ├── workspace_context.py     # Resolve workspace from JWT, attach to request state
│   │       └── error_handler.py         # Global exception → JSON error response
│   │
│   ├── services/
│   │   ├── __init__.py
│   │   ├── auth_service.py              # Signup, login, token generation, password reset
│   │   ├── onboarding_service.py        # Onboarding status, first request check
│   │   ├── dashboard_service.py         # KPI aggregation, chart data
│   │   ├── usage_service.py             # Usage explorer queries, CSV export
│   │   ├── recommendation_service.py    # Recommendation CRUD, status transitions
│   │   ├── recommendation_engine.py     # 5 detection rules, savings calculation
│   │   ├── log_service.py              # Request log queries, detail, search
│   │   ├── alert_service.py             # Alert CRUD
│   │   ├── alert_engine.py              # Alert evaluation logic (budget, spike, daily)
│   │   ├── settings_service.py          # General settings, privacy
│   │   ├── key_service.py              # Preto key CRUD, provider key CRUD, encryption
│   │   ├── team_service.py              # Invite, role change, ownership transfer
│   │   ├── billing_service.py           # Stripe integration, plan management
│   │   ├── workspace_service.py         # Workspace CRUD
│   │   ├── email_service.py             # Email sending (verification, invite, reset, weekly report)
│   │   └── pricing_service.py           # Pricing table management
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── user.py                      # SQLAlchemy User model
│   │   ├── workspace.py                 # Workspace model
│   │   ├── workspace_member.py          # WorkspaceMember (user-workspace-role junction)
│   │   ├── invite.py                    # Invite model
│   │   ├── preto_api_key.py             # PretoApiKey model
│   │   ├── stored_provider_key.py       # StoredProviderKey model
│   │   ├── recommendation.py            # Recommendation model
│   │   ├── alert_rule.py                # AlertRule model
│   │   ├── alert_event.py               # AlertEvent model
│   │   ├── refresh_token.py             # RefreshToken model
│   │   ├── model_pricing.py             # ModelPricing model
│   │   └── base.py                      # SQLAlchemy declarative base, common mixins
│   │
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py                      # SignupRequest, LoginRequest, TokenResponse, etc.
│   │   ├── onboarding.py               # OnboardingStatus, VerifyResponse
│   │   ├── dashboard.py                # KPIResponse, SpendOverTimeResponse, etc.
│   │   ├── usage.py                    # UsageByModelResponse, UsageByFeatureResponse, etc.
│   │   ├── recommendations.py          # RecommendationList, RecommendationDetail, etc.
│   │   ├── logs.py                     # LogListResponse, LogDetailResponse
│   │   ├── alerts.py                   # AlertRuleCreate, AlertRuleResponse, AlertHistoryResponse
│   │   ├── settings.py                 # GeneralSettings, PrivacySettings
│   │   ├── keys.py                     # KeyCreateResponse, KeyListResponse, ProviderKeyCreate
│   │   ├── team.py                     # InviteRequest, TeamMemberResponse, RoleChangeRequest
│   │   ├── billing.py                  # BillingInfoResponse, PlanComparison
│   │   ├── workspaces.py              # WorkspaceListResponse, WorkspaceCreateRequest
│   │   ├── common.py                   # Pagination, DateRangeParams, ErrorResponse, enums
│   │   └── health.py                   # HealthResponse
│   │
│   ├── repositories/
│   │   ├── __init__.py
│   │   ├── user_repo.py                 # User CRUD (PostgreSQL)
│   │   ├── workspace_repo.py            # Workspace CRUD
│   │   ├── member_repo.py              # Workspace member CRUD
│   │   ├── invite_repo.py              # Invite CRUD
│   │   ├── key_repo.py                 # API key + provider key CRUD
│   │   ├── recommendation_repo.py      # Recommendation CRUD
│   │   ├── alert_repo.py               # Alert rule + event CRUD
│   │   ├── token_repo.py               # Refresh token CRUD
│   │   ├── pricing_repo.py             # Pricing table CRUD
│   │   └── analytics_repo.py           # ClickHouse queries (dashboard, usage, logs, recommendations)
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── security.py                  # Password hashing (bcrypt), JWT encode/decode, AES-256
│   │   ├── permissions.py               # RBAC decorator/dependency (require_role)
│   │   ├── exceptions.py               # Custom exception classes (AppError, NotFoundError, etc.)
│   │   ├── database.py                  # PostgreSQL async session factory (SQLAlchemy)
│   │   ├── clickhouse.py               # ClickHouse client connection pool
│   │   ├── redis.py                     # Redis client
│   │   └── constants.py                 # Plan limits, role names, default values
│   │
│   └── workers/
│       ├── __init__.py
│       ├── celery_app.py                # Celery app configuration
│       ├── tasks/
│       │   ├── __init__.py
│       │   ├── recommendation_task.py   # Nightly recommendation generation
│       │   ├── alert_budget_task.py     # Every 5 min: budget threshold check
│       │   ├── alert_spike_task.py      # Every hour: spend spike check
│       │   ├── alert_daily_task.py      # Every hour: daily limit check
│       │   ├── retention_task.py        # Nightly: data retention enforcement
│       │   ├── savings_tracking_task.py # Nightly: implemented savings tracking
│       │   ├── weekly_report_task.py    # Weekly: email report
│       │   ├── invite_cleanup_task.py   # Nightly: expire old invites
│       │   └── email_task.py            # Async email sending (used by all other tasks)
│       └── schedules.py                 # Celery Beat schedule configuration
│
├── migrations/
│   ├── env.py                           # Alembic environment
│   ├── script.py.mako                   # Alembic template
│   ├── alembic.ini
│   └── versions/
│       ├── 001_create_users.py
│       ├── 002_create_workspaces.py
│       ├── 003_create_workspace_members.py
│       ├── 004_create_invites.py
│       ├── 005_create_preto_api_keys.py
│       ├── 006_create_stored_provider_keys.py
│       ├── 007_create_recommendations.py
│       ├── 008_create_alert_rules.py
│       ├── 009_create_alert_events.py
│       ├── 010_create_refresh_tokens.py
│       ├── 011_create_model_pricing.py
│       └── 012_seed_pricing_data.py
│
├── tests/
│   ├── __init__.py
│   ├── conftest.py                      # Shared fixtures (test DB, test client, auth helpers)
│   ├── factories.py                     # Factory Boy factories (UserFactory, WorkspaceFactory, etc.)
│   ├── unit/
│   │   ├── __init__.py
│   │   ├── test_auth_service.py
│   │   ├── test_recommendation_engine.py
│   │   ├── test_alert_engine.py
│   │   ├── test_cost_calculation.py
│   │   ├── test_permissions.py
│   │   ├── test_security.py             # JWT, bcrypt, AES-256
│   │   └── test_schemas.py              # Pydantic validation edge cases
│   ├── integration/
│   │   ├── __init__.py
│   │   ├── test_auth_endpoints.py
│   │   ├── test_onboarding_endpoints.py
│   │   ├── test_dashboard_endpoints.py
│   │   ├── test_usage_endpoints.py
│   │   ├── test_recommendation_endpoints.py
│   │   ├── test_log_endpoints.py
│   │   ├── test_alert_endpoints.py
│   │   ├── test_settings_endpoints.py
│   │   ├── test_key_endpoints.py
│   │   ├── test_team_endpoints.py
│   │   ├── test_billing_endpoints.py
│   │   └── test_workspace_endpoints.py
│   └── workers/
│       ├── __init__.py
│       ├── test_recommendation_task.py
│       ├── test_alert_tasks.py
│       ├── test_retention_task.py
│       └── test_weekly_report_task.py
│
├── scripts/
│   ├── setup.sh                         # First-time dev setup
│   ├── seed_data.py                     # Seed test workspace, users, pricing
│   ├── migrate.sh                       # Run Alembic migrations
│   └── create_superuser.py              # Create admin user for testing
│
├── deployments/
│   ├── docker/
│   │   ├── Dockerfile                   # Multi-stage build (slim Python)
│   │   ├── Dockerfile.dev               # Dev image with hot-reload
│   │   └── Dockerfile.worker            # Celery worker image
│   ├── docker-compose.yaml              # Full local stack
│   ├── docker-compose.dev.yaml          # Dev overrides
│   └── kubernetes/
│       ├── api-deployment.yaml
│       ├── api-service.yaml
│       ├── api-hpa.yaml
│       ├── worker-deployment.yaml       # Celery worker
│       ├── beat-deployment.yaml         # Celery Beat scheduler
│       ├── configmap.yaml
│       ├── secret.yaml
│       └── ingress.yaml
│
├── .github/
│   └── workflows/
│       ├── ci.yaml                      # Lint + test + type-check on every PR
│       ├── release.yaml                 # Build + push Docker image on tag
│       └── migration-check.yaml         # Verify no pending migrations
│
├── pyproject.toml                       # Project metadata, dependencies, tool config
├── uv.lock                              # Lockfile (using uv package manager)
├── Makefile                             # Build, test, lint, run commands
├── .env.example
├── .pre-commit-config.yaml              # Pre-commit hooks (ruff, mypy)
├── README.md
├── CONTRIBUTING.md
├── LICENSE                              # Apache 2.0
└── CHANGELOG.md
```

### 2.1 Structure Rationale

| Directory | Pattern | Why |
|---|---|---|
| `app/api/v1/` | Route files grouped by domain | Each file = one FastAPI router. Easy to find endpoints. Version prefix for future `/api/v2/`. |
| `app/services/` | Service layer pattern | Business logic isolated from HTTP layer. Services are testable without HTTP. |
| `app/models/` | SQLAlchemy ORM models | One model per file. Maps to PostgreSQL tables. |
| `app/schemas/` | Pydantic request/response schemas | Separate from ORM models. API contract is independent of database schema. |
| `app/repositories/` | Repository pattern | Database queries isolated. Easy to swap implementation (e.g., test doubles). ClickHouse and PostgreSQL queries live here. |
| `app/core/` | Cross-cutting concerns | Security, database connections, constants. Imported by all layers. |
| `app/workers/` | Background tasks | Celery app + task definitions. Deployed as separate container. |
| `migrations/` | Alembic migrations | Auto-generated from SQLAlchemy models. Versioned, reversible. |
| `tests/` | Mirror of app structure | Unit tests for services/engines, integration tests for endpoints, worker tests for background jobs. |

---

## 3. Dependency Stack

### 3.1 Core Dependencies

| Dependency | Purpose | Why This One |
|---|---|---|
| **FastAPI** | Web framework | Async, typed, auto-docs, Pydantic-native. Best Python framework for APIs. |
| **uvicorn** | ASGI server | Production-grade, async. Used with `--workers` for multi-process. |
| **Pydantic v2** | Validation + serialization | 5-50x faster than v1 (Rust core). Every request/response is typed. |
| **SQLAlchemy 2.0** (async) | PostgreSQL ORM | Async support, best-in-class ORM. `asyncpg` driver underneath. |
| **asyncpg** | PostgreSQL driver | Fastest Python PostgreSQL driver. Pure async. |
| **clickhouse-connect** | ClickHouse client | Official Altinity client. Supports native protocol, connection pooling. |
| **redis[hiredis]** | Redis client | `redis-py` with `hiredis` C parser for 10x faster parsing. |
| **Celery** | Task queue | De facto standard for Python background jobs. Proven at scale. |
| **celery[redis]** | Celery broker | Redis as both broker and result backend. Simple, no extra infra. |
| **python-jose[cryptography]** | JWT tokens | JOSE standard implementation. RS256 support. |
| **passlib[bcrypt]** | Password hashing | bcrypt with configurable cost factor. |
| **cryptography** | AES-256 encryption | For stored provider key encryption/decryption. |
| **stripe** | Billing | Official Stripe Python SDK. Webhooks, checkout, portal. |
| **httpx** | HTTP client | Async HTTP client for OAuth callbacks, provider key testing, webhook delivery. |
| **emails** or **SendGrid SDK** | Email sending | Transactional emails (verification, invite, reset, weekly report). |
| **Alembic** | Database migrations | Auto-generates migrations from SQLAlchemy model changes. |

### 3.2 Development & Quality Dependencies

| Dependency | Purpose |
|---|---|
| **ruff** | Linter + formatter (replaces black, isort, flake8). Extremely fast (Rust). |
| **mypy** | Static type checking. Catches type errors before runtime. |
| **pytest** | Test framework. |
| **pytest-asyncio** | Async test support for FastAPI/SQLAlchemy. |
| **pytest-cov** | Coverage reporting. |
| **factory-boy** | Test data factories (UserFactory, WorkspaceFactory, etc.). |
| **httpx** (in tests) | `AsyncClient` for integration testing FastAPI endpoints. |
| **testcontainers** | Spin up PostgreSQL, ClickHouse, Redis in Docker for integration tests. |
| **faker** | Generate realistic test data. |
| **pre-commit** | Git hooks for linting/formatting on commit. |

### 3.3 Observability Dependencies

| Dependency | Purpose |
|---|---|
| **structlog** | Structured JSON logging. Async-friendly. |
| **prometheus-fastapi-instrumentator** | Auto-instrument FastAPI with Prometheus metrics. |
| **opentelemetry-sdk** | Distributed tracing (optional, for staging/prod). |
| **sentry-sdk[fastapi]** | Error tracking (optional, recommended for production). |

### 3.4 What We Do NOT Use (and Why)

| Not Using | Why |
|---|---|
| **Django** | Too opinionated. FastAPI is lighter, faster, better for APIs. Django's template engine/admin is irrelevant. |
| **Flask** | No native async, no Pydantic, no auto-docs. FastAPI is strictly better for APIs. |
| **Tortoise ORM** | Less mature than SQLAlchemy. Smaller community. |
| **Dramatiq** | Good alternative to Celery, but Celery has wider adoption and more monitoring tools. |
| **GraphQL** | REST is simpler for this use case. Dashboard endpoints are well-defined, not arbitrary graphs. |
| **MongoDB** | Relational data (users, workspaces, RBAC) needs PostgreSQL. ClickHouse handles time-series. |

---

## 4. Package-by-Package Breakdown

### 4.1 `app/main.py` — App Factory

**Responsibility:** Create and configure the FastAPI application.

**Initialization order (lifespan):**
1. Load settings from environment / config
2. Initialize structlog logger
3. Connect to PostgreSQL (async engine + session factory)
4. Connect to ClickHouse (connection pool)
5. Connect to Redis (connection pool)
6. Register exception handlers (global error → JSON)
7. Register middleware (auth, rate limit, request ID, CORS)
8. Include API v1 router
9. Yield (app running)
10. On shutdown: close DB pools, flush logs

**Key pattern:** Use FastAPI's `lifespan` context manager for startup/shutdown. All database connections are async.

### 4.2 `app/api/deps.py` — Shared Dependencies

**Responsibility:** FastAPI dependency injection functions used across all routers.

**Dependencies provided:**
- `get_db()` → Yields an async SQLAlchemy session. Auto-commits on success, rollbacks on exception.
- `get_current_user()` → Extracts JWT from `Authorization` header, validates, returns User object. Raises `401` if invalid.
- `get_current_workspace()` → Resolves active workspace from JWT claims or `X-Workspace-Id` header. Returns Workspace object with user's role.
- `require_role(roles: list[str])` → Dependency factory. Returns a dependency that checks if current user's role in current workspace is in the allowed list. Raises `403` if not.
- `get_date_range()` → Parses `from` and `to` query params into validated DateRange. Enforces plan retention limits.
- `get_pagination()` → Parses `page` and `per_page` query params. Validates bounds.
- `get_analytics_repo()` → Returns ClickHouse repository instance.
- `get_redis()` → Returns Redis client instance.

### 4.3 `app/services/recommendation_engine.py` — Detection Rules

**Responsibility:** The core recommendation engine that analyzes usage data and generates optimization recommendations.

**Architecture:**
- Called by the nightly Celery task (`recommendation_task.py`)
- Reads from ClickHouse (7-day rolling window)
- Writes to PostgreSQL (`recommendations` table)
- Each rule is a method on the engine class
- Rules run independently — each returns a recommendation or `None`

**Rule execution flow per workspace:**
1. Check if workspace has ≥ 100 requests in 7-day window (BR-14). If not, skip.
2. Run all 5 detection rules in parallel (async)
3. For each rule that generates a result: upsert into `recommendations` table
4. Mark stale recommendations (previously active but no longer triggered) as auto-dismissed

**The 5 rules, in detail:**

**Rule 1 — Model Downgrade:**
- ClickHouse query: `SELECT count(), sum(cost_usd), avg(total_tokens) FROM llm_requests WHERE model LIKE 'gpt-4%' AND total_tokens < 500 AND timestamp > now() - INTERVAL 7 DAY AND workspace_id = {id}`
- If count ≥ 10: calculate savings = count × (gpt4_avg_cost - gpt35_equivalent_cost)
- Evidence: breakdown by token range (<100, 100-300, 300-500)

**Rule 2 — Duplicate Caching:**
- ClickHouse query: `SELECT prompt_hash, count() as cnt, sum(cost_usd) as total FROM llm_requests WHERE ... GROUP BY prompt_hash HAVING cnt >= 3 ORDER BY total DESC LIMIT 20`
- Savings = total_cost_of_duplicates - (cost_of_one_request_per_hash × unique_hash_count)
- Works even if prompt logging is OFF (uses prompt_hash)

**Rule 3 — Cheaper Embeddings:**
- Query: requests where endpoint = `/embeddings` AND model = `text-embedding-3-large` AND avg input_tokens < 500
- Savings = cost difference between large and small model

**Rule 4 — Prompt Optimization:**
- Query: requests where input_tokens > 2000 AND output_tokens < 500 AND model like gpt-4%, grouped by prompt_hash having count ≥ 5
- Estimate 40% input token reduction as achievable
- Evidence: top bloated prompts (truncated if logging ON, token distribution if OFF)

**Rule 5 — Rate Limit Waste:**
- Query: count of requests where http_status_code = 429 in 7 days
- Waste = count × average cost of retry
- Evidence: peak hours when rate limits hit most

### 4.4 `app/services/alert_engine.py` — Alert Evaluation

**Responsibility:** Evaluate alert conditions and fire notifications.

**Called by:** Multiple Celery Beat tasks at different intervals.

**Budget threshold evaluation (every 5 min):**
1. Query ClickHouse: `SELECT sum(cost_usd) FROM llm_requests WHERE workspace_id = {id} AND timestamp >= toStartOfMonth(now())`
2. For each budget alert in this workspace: check if spend crossed any configured threshold (50%, 80%, 100%)
3. Check Redis to see if this threshold already fired this month: `alert:threshold:{alert_id}:{YYYY-MM}:{pct}`
4. If not fired: send notification, mark as fired in Redis (TTL 35 days)
5. Include in notification: current spend, budget, percentage, projected month-end (linear extrapolation), top contributing model

**Spend spike evaluation (every hour):**
1. Query ClickHouse: current 24-hour rolling spend + 7-day daily average
2. If current > average × (1 + threshold_pct/100): spike detected
3. Check cooldown in Redis: `alert:cooldown:{alert_id}` (24-hour TTL)
4. If not in cooldown: send notification, set cooldown

**Daily limit evaluation (every hour):**
1. Query ClickHouse: `sum(cost_usd)` for today (since midnight UTC)
2. If exceeds configured daily limit: send notification
3. One notification per day (tracked via Redis)

### 4.5 `app/repositories/analytics_repo.py` — ClickHouse Queries

**Responsibility:** All read queries against ClickHouse for dashboard, usage explorer, logs, and recommendation data.

**Key design patterns:**
- All queries are parameterized (never string interpolation)
- All queries filter by `workspace_id` first (partition key)
- Date range filtering using `timestamp BETWEEN {from} AND {to}`
- Results mapped to Pydantic schemas before returning
- Connection pooling via `clickhouse-connect` pool

**Query categories:**

| Category | Queries |
|---|---|
| **Dashboard KPIs** | Total spend, total requests, avg cost/request, month-over-month comparison |
| **Spend over time** | Time-bucketed cost by model (auto-granularity: hourly/daily/weekly) |
| **Cost by model** | Grouped aggregation with percentages |
| **Cost by feature** | Grouped by feature_tag, with untagged bucket |
| **Usage by model/feature/user/day/hour** | Same pattern with different GROUP BY |
| **Recent activity** | Last 10 requests (simple ORDER BY timestamp DESC LIMIT 10) |
| **Request logs** | Paginated, filtered, sorted query with LIMIT/OFFSET |
| **Request detail** | Single row lookup by preto_request_id |
| **Recommendation data** | Aggregations for each detection rule (grouped by model, prompt_hash, etc.) |
| **Alert data** | Current month spend, rolling averages, daily totals |

**Performance strategy:** Use `llm_metrics_hourly` materialized view for dashboard and usage queries (pre-aggregated). Use `llm_requests` base table only for request logs, search, and recommendation analysis (row-level).

---

## 5. Configuration Management

### 5.1 Settings Class (`app/config.py`)

Uses `pydantic-settings` to load from environment variables with type validation:

**Configuration groups:**

```
APP:
  debug: false
  environment: "production"           # development, staging, production
  secret_key: "..."                   # For JWT signing
  allowed_origins: ["https://preto.ai", "https://app.preto.ai"]

DATABASE:
  postgres_dsn: "postgresql+asyncpg://user:pass@host:5432/preto"
  postgres_pool_size: 20
  postgres_max_overflow: 10

CLICKHOUSE:
  host: "localhost"
  port: 8123
  database: "preto"
  username: "default"
  password: ""
  pool_size: 10

REDIS:
  url: "redis://localhost:6379/0"
  pool_size: 20

AUTH:
  jwt_algorithm: "HS256"
  access_token_expire_minutes: 60
  refresh_token_expire_days: 30
  password_reset_expire_minutes: 60
  email_verify_expire_hours: 24
  email_verify_grace_hours: 72
  max_login_attempts: 5
  lockout_minutes: 30

ENCRYPTION:
  aes_key: "..."                      # 32-byte hex key for AES-256

EMAIL:
  provider: "sendgrid"                # sendgrid, ses, smtp
  sendgrid_api_key: "..."
  from_address: "noreply@preto.ai"
  from_name: "Preto.ai"

STRIPE:
  secret_key: "sk_..."
  webhook_secret: "whsec_..."
  price_id_pro: "price_..."
  price_id_business: "price_..."

CELERY:
  broker_url: "redis://localhost:6379/1"
  result_backend: "redis://localhost:6379/2"

OBSERVABILITY:
  log_level: "INFO"
  log_format: "json"                  # json, console
  sentry_dsn: ""
  metrics_enabled: true
```

### 5.2 Environment Variable Convention

All settings overridable via environment variables with `PRETO_` prefix:

| Setting | Environment Variable |
|---|---|
| `database.postgres_dsn` | `PRETO_DATABASE__POSTGRES_DSN` |
| `auth.jwt_algorithm` | `PRETO_AUTH__JWT_ALGORITHM` |
| `stripe.secret_key` | `PRETO_STRIPE__SECRET_KEY` |

Double underscore (`__`) separates nested groups (pydantic-settings convention).

---

## 6. Authentication & Authorization

### 6.1 JWT Token Strategy

**Access token:**
- Algorithm: HS256 (symmetric, fast) or RS256 (asymmetric, if microservices need to verify)
- Expiry: 60 minutes
- Payload: `{"sub": user_id, "workspace_id": default_workspace_id, "exp": ..., "iat": ...}`
- Stored: Client-side only (localStorage or httpOnly cookie)

**Refresh token:**
- Random 64-character hex string (not JWT)
- SHA-256 hash stored in PostgreSQL `refresh_tokens` table
- Expiry: 30 days
- Revocable (delete from DB = invalidated)
- One-time use: each refresh returns a new refresh token and invalidates the old one

### 6.2 OAuth Flow

**Google OAuth 2.0:**
1. Frontend redirects to `GET /api/v1/auth/oauth/google`
2. Backend constructs Google authorization URL with: client_id, redirect_uri, scope (email, profile), state (CSRF token)
3. User consents on Google
4. Google redirects to `GET /api/v1/auth/oauth/callback?code=...&state=...`
5. Backend exchanges code for Google access token
6. Backend fetches user profile from Google (email, name)
7. Create or link account (same logic for GitHub)
8. Return JWT tokens, redirect to frontend

**Account linking logic:**
- If email matches existing email/password account → link OAuth to existing account
- If email matches existing OAuth account with different provider → show error to user
- If new email → create new account (email auto-verified for OAuth)

### 6.3 RBAC Enforcement

**Implementation:** FastAPI dependency injection.

**Usage in route handlers:**

Conceptual pattern:
- Route defines required role(s) as a dependency parameter
- Dependency checks `workspace_members.role` for current user + current workspace
- If role insufficient: raise `403 Forbidden` with `{"error": "forbidden", "message": "Admin or Owner role required"}`

**Permission matrix (from BR-09):**

| Action | Owner | Admin | Viewer |
|---|---|---|---|
| Read dashboard, usage, recommendations, logs | ✅ | ✅ | ✅ |
| Create/edit alerts | ✅ | ✅ | ❌ |
| Manage API keys | ✅ | ✅ | ❌ |
| Manage team | ✅ | ✅ | ❌ |
| Manage stored provider keys | ✅ | ✅ | ❌ |
| Mark recommendations implemented/dismissed | ✅ | ✅ | ❌ |
| Edit settings | ✅ | ✅ | ❌ |
| Manage billing | ✅ | ❌ | ❌ |
| Delete workspace | ✅ | ❌ | ❌ |
| Transfer ownership | ✅ | ❌ | ❌ |

### 6.4 Account Lockout

- Track failed login attempts in Redis: `login_attempts:{email}` (15-minute sliding window)
- 5 failed attempts → 5 minute lock
- 10 failed attempts → 30 minute lock
- 15+ attempts → 24 hour lock
- Lockout key: `login_lock:{email}` with TTL
- Successful login: clear attempt counter

---

## 7. Database Access Patterns

### 7.1 PostgreSQL (SQLAlchemy Async)

**Session management:**
- Use FastAPI dependency that yields an async session
- Session auto-commits on successful request, rollbacks on exception
- Connection pool: 20 connections, 10 overflow

**Common query patterns:**
- Create: `session.add(model_instance)` → `session.flush()` → `session.commit()`
- Read single: `session.get(Model, id)` or `select(Model).where(Model.id == id)`
- Read list: `select(Model).where(...).order_by(...).limit(...).offset(...)`
- Update: Load model, modify attributes, commit (SQLAlchemy tracks changes)
- Delete: `session.delete(model_instance)` → `session.commit()`

**Relationships loaded eagerly where needed:**
- User → WorkspaceMembers (when resolving workspace context)
- Workspace → Members (when listing team)
- AlertRule → AlertEvents (when showing history)

### 7.2 ClickHouse (Read-Only)

**Connection pattern:**
- Use `clickhouse-connect` with connection pool
- All queries are read-only from preto-api's perspective
- preto-proxy writes to ClickHouse; preto-api only reads

**Query execution pattern:**
1. Get connection from pool
2. Execute parameterized query
3. Map result rows to Pydantic schema
4. Return connection to pool

**Critical queries to optimize:**
- Dashboard KPIs: Use `llm_metrics_hourly` materialized view, not base table
- Usage Explorer: Use materialized view with GROUP BY on the requested dimension
- Request Logs: Query base `llm_requests` table with LIMIT/OFFSET (ClickHouse handles this efficiently with ORDER BY on partition key)
- Recommendation analysis: Query base table with specific WHERE clauses per rule

### 7.3 Redis Usage

| Pattern | Key | Purpose | TTL |
|---|---|---|---|
| **Cache** | `cache:dashboard:kpis:{ws_id}:{hash}` | Dashboard KPI results | 60s |
| **Cache** | `cache:recs:{ws_id}` | Recommendation list | 5 min |
| **Cache** | `cache:workspace:{ws_id}` | Workspace settings | 5 min |
| **Rate limit** | `rate_limit:api:{user_id}:{minute}` | API rate limiter (60/min) | 120s |
| **Session** | `login_attempts:{email}` | Failed login counter | 15 min |
| **Session** | `login_lock:{email}` | Account lockout | Variable |
| **Alert tracking** | `alert:threshold:{id}:{month}:{pct}` | Budget threshold fired | 35 days |
| **Alert tracking** | `alert:cooldown:{id}` | Spike alert cooldown | 24 hours |
| **Onboarding** | `onboarding:first_request:{ws_id}` | Cache first request check | 5 min |

---

## 8. Background Jobs & Scheduling

### 8.1 Celery Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│  Celery Beat     │────►│  Redis Broker    │────►│  Celery Workers  │
│  (scheduler)     │     │  (task queue)    │     │  (2-4 workers)   │
└─────────────────┘     └─────────────────┘     └─────────────────┘
                                                        │
                                                  ┌─────┴─────┐
                                                  │ PostgreSQL │
                                                  │ ClickHouse │
                                                  │ Redis      │
                                                  │ SendGrid   │
                                                  └───────────┘
```

**Deployment:**
- Celery Beat: 1 instance (runs as separate container). Submits tasks to Redis on schedule.
- Celery Workers: 2-4 instances (separate container). Process tasks from Redis.
- Both use the same codebase but different entry points.

### 8.2 Schedule Configuration

| Task | Schedule | Description |
|---|---|---|
| `recommendation_task` | Daily 03:00 UTC | Analyze 7-day window, run 5 rules per workspace |
| `alert_budget_task` | Every 5 minutes | Check budget thresholds for all active budget alerts |
| `alert_spike_task` | Every 60 minutes | Check spend spikes for all active spike alerts |
| `alert_daily_task` | Every 60 minutes | Check daily limits for all active daily limit alerts |
| `retention_task` | Daily 02:00 UTC | Soft-delete expired ClickHouse data per plan |
| `retention_purge_task` | Daily 02:30 UTC | Hard-delete soft-deleted data older than 7 days |
| `savings_tracking_task` | Daily 04:00 UTC | Update before/after comparison for implemented recommendations |
| `weekly_report_task` | Monday 09:00 (per workspace TZ) | Generate and send weekly email summary |
| `invite_cleanup_task` | Daily 01:00 UTC | Mark expired invites (>7 days) |

### 8.3 Task Design Principles

- **Idempotent:** Every task can be safely re-run without side effects. Use upserts, check-before-write.
- **Batched:** Tasks iterate over all relevant workspaces, not one task per workspace. Reduces Redis overhead.
- **Timeout:** Each task has a `soft_time_limit` (5 min) and `time_limit` (10 min). Prevents runaway tasks.
- **Retry:** Failed tasks retry 3x with exponential backoff. Dead letter queue for investigation.
- **Logging:** Every task logs start, workspace count, duration, and outcome.

### 8.4 Recommendation Task Flow (Detailed)

```
[1] Load all active workspaces from PostgreSQL
    │
[2] For each workspace (batched, 50 at a time):
    │
    ├── [2a] Query ClickHouse: count requests in 7-day window
    │   → If < 100: skip this workspace (BR-14)
    │
    ├── [2b] Run Rule 1 (model downgrade) → returns recommendation or None
    ├── [2c] Run Rule 2 (duplicate caching) → returns recommendation or None
    ├── [2d] Run Rule 3 (cheaper embeddings) → returns recommendation or None
    ├── [2e] Run Rule 4 (prompt optimization) → returns recommendation or None
    ├── [2f] Run Rule 5 (rate limit waste) → returns recommendation or None
    │
    ├── [2g] Upsert recommendations to PostgreSQL
    │   → New: INSERT with status = 'active'
    │   → Existing active: UPDATE savings, evidence, updated_at
    │   → Previously active but rule no longer triggers: keep as-is (don't auto-dismiss)
    │
    └── [2h] Invalidate Redis cache: DELETE cache:recs:{ws_id}
    │
[3] Log summary: "Processed {n} workspaces, generated {m} recommendations, duration: {s}s"
```

---

## 9. Recommendation Engine

Covered in detail in Section 4.3. Additional notes:

### 9.1 Savings Calculation Accuracy

All savings are **estimates**, clearly labeled as such. Calculation approach:
- Use actual token counts from ClickHouse (not estimates)
- Multiply by actual pricing from pricing table
- Extrapolate 7-day data to monthly estimate: `monthly = weekly × (30/7)`
- Round to nearest dollar for display

### 9.2 Recommendation Lifecycle

```
[Generated] → active
    │
    ├──► [Implemented] → tracks savings (before/after comparison)
    │       └──► after 3 days: shows tracking_status
    │
    ├──► [Dismissed] → hidden, with reason
    │       └──► reason: not_applicable | already_doing | too_risky
    │
    ├──► [Snoozed] → hidden until snooze expires, then re-evaluated
    │       └──► snooze_days: 7 | 14 | 30
    │
    └──► [Auto-refreshed] → nightly job updates savings/evidence if still triggered
```

### 9.3 Savings Tracking (Post-Implementation)

For implemented recommendations:
1. Record `implemented_at` timestamp
2. Daily job (`savings_tracking_task`) calculates:
   - `before_avg_daily_cost`: Average daily cost for affected category in 7 days before implementation
   - `after_avg_daily_cost`: Average daily cost in days since implementation
   - `actual_savings`: `(before - after) × 30` (monthly extrapolation)
3. Status: `"measuring"` for first 3 days, then `"on_track"` / `"below_expected"` / `"exceeding_expectations"`
4. Thresholds: on_track = actual ≥ 70% of predicted; below = 30-70%; exceeding = > 130%

---

## 10. Alert Processing Engine

Covered in detail in Section 4.4. Additional notes:

### 10.1 Notification Delivery

**Email (all plans):**
- Use email service (SendGrid/SES)
- HTML template per alert type
- Include: alert name, trigger details, current spend, link to dashboard

**Slack webhook (Pro+ plans):**
- POST to configured webhook URL
- JSON payload with formatted message blocks
- Retry 3x on failure

**Generic webhook (Business plan):**
- POST to configured URL
- JSON payload with standardized schema
- Include HMAC signature header for verification
- Retry 3x on failure, log delivery status

### 10.2 Alert Deduplication

- Budget thresholds: fire once per threshold per month (Redis key per month)
- Spend spikes: 24-hour cooldown after firing (Redis TTL)
- Daily limits: once per day (Redis key per day)
- Model budgets: once per threshold per month (same as budget)

---

## 11. Caching Strategy

### 11.1 Cache Invalidation Rules

| Data | Cache TTL | Invalidation |
|---|---|---|
| Dashboard KPIs | 60 seconds | Auto-expire. No manual invalidation needed (data freshness = 60s per BR-17). |
| Recommendation list | 5 minutes | Explicit invalidation when user implements/dismisses/snoozes. Also invalidated nightly after recommendation task. |
| Workspace settings | 5 minutes | Explicit invalidation when settings updated. |
| User session data | 30 days | Explicit invalidation on logout. |
| Plan limits | 5 minutes | Explicit invalidation on plan change. |

### 11.2 Cache-Aside Pattern

For all cached data:
1. Check Redis first
2. If hit: return cached data
3. If miss: query database, store in Redis with TTL, return data

**No write-through:** Writes go directly to PostgreSQL/ClickHouse. Cache updated on next read (after TTL expires) or explicitly invalidated.

---

## 12. Email & Notifications

### 12.1 Email Types

| Email | Trigger | Template |
|---|---|---|
| **Verification** | Signup | "Verify your email" + button link (24-hour expiry) |
| **Welcome** | After first request received | "Your first request is tracked!" + dashboard link |
| **Password reset** | Forgot password | "Reset your password" + button link (1-hour expiry) |
| **Invite** | Team invite | "You've been invited to {workspace}" + accept link (7-day expiry) |
| **Budget alert** | Budget threshold crossed | "Spending alert: {pct}% of budget reached" |
| **Spike alert** | Spend spike detected | "Unusual spending detected" |
| **Weekly report** | Monday 9 AM (workspace TZ) | Total spend, top models, top recommendations, week-over-week |

### 12.2 Email Sending Architecture

All emails sent asynchronously via Celery task:
1. Service calls `email_service.send_verification(user)` 
2. `email_service` dispatches `email_task.delay(type, recipient, template_data)`
3. Celery worker picks up task, renders template, sends via SendGrid/SES
4. Retry 3x on failure

**Why async:** Email sending is slow (100-500ms per email). Never block an API response for email delivery.

---

## 13. Billing Integration (Stripe)

### 13.1 Stripe Objects Mapping

| Preto Concept | Stripe Object |
|---|---|
| Workspace | Stripe Customer |
| Plan (Pro/Business) | Stripe Product + Price |
| Subscription | Stripe Subscription |
| Payment | Stripe PaymentIntent (via Checkout) |
| Invoice | Stripe Invoice |

### 13.2 Upgrade Flow

1. User clicks "Upgrade to Pro" in billing settings
2. Backend creates Stripe Checkout Session with `price_id_pro`
3. Frontend redirects to Stripe Checkout hosted page
4. User enters payment details on Stripe
5. Stripe redirects back to `preto.ai/settings/billing?session_id=...`
6. Backend verifies session, updates workspace plan to `pro`
7. New limits apply immediately

### 13.3 Webhook Handling

**Endpoint:** `POST /api/v1/billing/webhook`

**Events handled:**
- `checkout.session.completed` → Upgrade plan
- `invoice.payment_succeeded` → Log successful payment
- `invoice.payment_failed` → Send email to owner, show banner in UI
- `customer.subscription.updated` → Sync plan changes
- `customer.subscription.deleted` → Downgrade to free

**Security:** Verify Stripe webhook signature using `webhook_secret`. Reject unsigned requests.

---

## 14. Error Handling Strategy

### 14.1 Exception Hierarchy

```
AppError (base)
├── AuthenticationError (401)
│   ├── InvalidCredentials
│   ├── TokenExpired
│   └── AccountLocked
├── AuthorizationError (403)
│   ├── InsufficientRole
│   └── EmailVerificationRequired
├── NotFoundError (404)
├── ConflictError (409)
│   └── DuplicateEmail
├── ValidationError (422)
├── PlanLimitError (402)
│   ├── RequestLimitReached
│   ├── SeatLimitReached
│   └── RetentionLimitReached
├── RateLimitError (429)
└── ExternalServiceError (502)
    ├── StripeError
    ├── EmailDeliveryError
    └── ClickHouseError
```

### 14.2 Global Exception Handler

Registered in `app/api/middleware/error_handler.py`:
- Catches all `AppError` subclasses → returns structured JSON with appropriate status code
- Catches `pydantic.ValidationError` → 422 with field-level details
- Catches `Exception` → 500 with generic message (log full traceback, never expose to client)
- Every error response includes `request_id` for debugging

### 14.3 Error Response Format

```
{
  "error": {
    "code": "insufficient_role",
    "message": "Admin or Owner role required for this action.",
    "details": { "required_role": "admin", "current_role": "viewer" }
  },
  "meta": {
    "request_id": "uuid"
  }
}
```

---

## 15. Testing Strategy

### 15.1 Test Pyramid

```
         ╱  E2E Tests  ╲           → Playwright (owned by preto-web, not preto-api)
        ╱────────────────╲
       ╱ Integration Tests╲       → Real DB via testcontainers, full HTTP
      ╱─────────────────────╲
     ╱    Unit Tests          ╲   → Mocked deps, fast, isolated
    ╱───────────────────────────╲
```

### 15.2 Unit Tests

**Location:** `tests/unit/`

| Test File | What It Tests |
|---|---|
| `test_auth_service.py` | Password hashing, JWT generation/validation, signup logic, login logic, lockout logic |
| `test_recommendation_engine.py` | Each of 5 detection rules with mock ClickHouse data. Edge cases: exactly 100 requests, zero tokens, unknown models |
| `test_alert_engine.py` | Budget threshold crossing, spike detection math, cooldown logic, deduplication |
| `test_cost_calculation.py` | Pricing lookup, prefix matching, fallback, edge cases |
| `test_permissions.py` | RBAC matrix — every role × every action combination |
| `test_security.py` | AES-256 round-trip, bcrypt hashing, JWT claims, token expiry |
| `test_schemas.py` | Pydantic validation: required fields, type coercion, enum validation, date range validation |

**Mocking approach:** Use `unittest.mock.AsyncMock` for database repos. Use `factory_boy` for test data.

**Coverage target:** 85%+ on `services/` and `core/` packages.

### 15.3 Integration Tests

**Location:** `tests/integration/`

**Setup:** `conftest.py` provides:
- PostgreSQL test database (via testcontainers or test-specific DB)
- ClickHouse test instance (via testcontainers)
- Redis test instance
- FastAPI `AsyncClient` (httpx) pointed at test app
- Auth helper: `create_authenticated_client(user, workspace, role)` returns pre-authed client
- Seed helpers: `seed_requests(workspace_id, count, ...)` inserts test data into ClickHouse

**Test cases by endpoint group:**

**Auth (test_auth_endpoints.py):**

| Test | Verifies |
|---|---|
| `test_signup_success` | Creates user, workspace, API key. Returns tokens. |
| `test_signup_duplicate_email` | Returns 409. |
| `test_signup_weak_password` | Returns 422 with field-level error. |
| `test_login_success` | Returns access + refresh tokens. |
| `test_login_wrong_password` | Returns 401. Does not reveal which field is wrong. |
| `test_login_lockout` | 5 failed attempts → 403 with lockout message. |
| `test_token_refresh` | Returns new token pair. Old refresh token invalidated. |
| `test_token_refresh_revoked` | Using revoked refresh token → 401. |
| `test_forgot_password` | Always returns 200 (no email enumeration). |
| `test_reset_password` | Valid token → password changed. All sessions invalidated. |
| `test_reset_password_expired` | Expired token → 401. |
| `test_logout` | Refresh token invalidated. |
| `test_email_verification_grace_period` | Unverified user can access API for 72 hours. |
| `test_email_verification_expired` | After 72 hours unverified → 403 on API calls. |

**Dashboard (test_dashboard_endpoints.py):**

| Test | Verifies |
|---|---|
| `test_kpis_with_data` | Returns correct totals for seeded request data. |
| `test_kpis_empty_workspace` | Returns $0 / 0 / empty for new workspace. |
| `test_kpis_date_range` | Filters correctly by from/to params. |
| `test_kpis_month_over_month` | Change percentage calculated correctly. |
| `test_spend_over_time_daily` | Returns correct granularity and series. |
| `test_spend_over_time_hourly` | ≤2 day range → hourly granularity. |
| `test_cost_by_model` | Grouped correctly, sorted by cost desc, Other bucket. |
| `test_cost_by_feature_untagged` | Untagged requests grouped as "Untagged". |
| `test_top_recommendations_insufficient_data` | <100 requests → progress indicator returned. |
| `test_recent_activity` | Returns last 10 requests in order. |
| `test_viewer_can_read` | Viewer role can access all dashboard endpoints. |

**Recommendations (test_recommendation_endpoints.py):**

| Test | Verifies |
|---|---|
| `test_list_active_recommendations` | Returns sorted by savings desc. |
| `test_recommendation_detail` | Full detail with evidence, implementation guide, risk. |
| `test_implement_recommendation` | Status changes, implemented_at set. |
| `test_implement_requires_admin` | Viewer → 403. |
| `test_dismiss_with_reason` | Status changes, reason stored. |
| `test_snooze_7_days` | Hidden until snooze expires. |
| `test_savings_tracking_measuring` | <3 days → "measuring" status. |
| `test_savings_tracking_on_track` | Actual savings ≥ 70% of predicted → "on_track". |

**Alerts (test_alert_endpoints.py):**

| Test | Verifies |
|---|---|
| `test_create_budget_alert` | Alert created with correct config. |
| `test_create_alert_viewer_forbidden` | Viewer → 403. |
| `test_list_alerts` | Returns all alerts for workspace. |
| `test_alert_history` | Returns past trigger events. |
| `test_toggle_alert` | Enable/disable works. |
| `test_delete_alert` | Soft-deletes alert. |
| `test_slack_webhook_requires_pro` | Free plan → 402 when adding Slack channel. |

**Team (test_team_endpoints.py):**

| Test | Verifies |
|---|---|
| `test_invite_by_email` | Invite created, email sent (mocked). |
| `test_invite_free_plan_seat_limit` | Free plan (1 seat) → 402. |
| `test_invite_bulk` | Comma-separated emails all receive invites. |
| `test_change_role` | Admin can change viewer to admin. |
| `test_cannot_change_own_role` | 400 error. |
| `test_transfer_ownership` | Old owner becomes admin. New owner becomes owner. |
| `test_remove_member` | Member removed, loses access. |
| `test_viewer_cannot_invite` | 403 error. |

**Settings & Keys (test_settings_endpoints.py, test_key_endpoints.py):**

| Test | Verifies |
|---|---|
| `test_create_preto_key` | Full key returned once. |
| `test_list_preto_keys_masked` | Keys are masked in list. |
| `test_revoke_key` | Status changes. Proxy rejects revoked key (if integration). |
| `test_max_10_keys` | 11th key creation → 400. |
| `test_store_provider_key` | Key encrypted, masked on read. |
| `test_test_provider_key_valid` | Mock OpenAI returns success. |
| `test_test_provider_key_invalid` | Mock OpenAI returns error. |
| `test_delete_provider_key` | Key removed. |
| `test_privacy_toggle` | prompt_logging_enabled updated. |
| `test_general_settings_update` | Workspace name, timezone updated. |

### 15.4 Worker Tests

**Location:** `tests/workers/`

| Test | Verifies |
|---|---|
| `test_recommendation_task_runs` | Task completes for workspace with sufficient data. |
| `test_recommendation_task_skips_low_data` | Workspace with <100 requests skipped. |
| `test_recommendation_model_downgrade` | Correct detection + savings for known test data. |
| `test_recommendation_duplicate_detection` | Duplicate prompt_hash correctly identified. |
| `test_alert_budget_threshold` | Alert fires at 80% threshold, not again until next month. |
| `test_alert_spike_detection` | Spike detected when 24h spend > 7d average × threshold. |
| `test_alert_cooldown` | Alert doesn't re-fire within 24h cooldown. |
| `test_retention_enforcement` | Data older than plan retention deleted. |
| `test_weekly_report_generates` | Report email sent with correct data. |

### 15.5 Fixtures & Factories

**Factory Boy factories** (`tests/factories.py`):
- `UserFactory`: name, email, hashed password, verified
- `WorkspaceFactory`: name, plan (free/pro/business), settings
- `MemberFactory`: user + workspace + role
- `PretoApiKeyFactory`: workspace, name, key hash
- `RecommendationFactory`: workspace, type, severity, savings
- `AlertRuleFactory`: workspace, type, config, channels

**ClickHouse seed helpers:**
- `seed_requests(workspace_id, count, model, tokens_range, days_back)` → Inserts realistic request data
- `seed_duplicates(workspace_id, prompt_hash, count)` → Inserts duplicate requests for recommendation testing
- `seed_rate_limits(workspace_id, count)` → Inserts 429 error requests

---

## 16. Build & CI/CD

### 16.1 Makefile

```
make install           # Install dependencies (uv sync)
make run               # Start API server (uvicorn)
make dev               # Start with auto-reload
make worker            # Start Celery worker
make beat              # Start Celery Beat scheduler
make test              # Run unit tests
make test-integration  # Run integration tests (requires Docker)
make test-all          # Unit + integration + worker tests
make lint              # Run ruff linter
make format            # Run ruff formatter
make typecheck         # Run mypy
make check-all         # lint + format-check + typecheck
make coverage          # Generate HTML coverage report
make migrate           # Run Alembic migrations (upgrade head)
make migrate-new MSG   # Create new migration
make migrate-down      # Rollback one migration
make seed              # Seed test data
make docker-build      # Build Docker image
make docker-push       # Push to registry
make clean             # Remove __pycache__, .pytest_cache, etc.
```

### 16.2 CI Pipeline (GitHub Actions)

**On every PR (`ci.yaml`):**

```
1. Checkout code
2. Setup Python 3.12
3. Install uv
4. Install dependencies (uv sync)
5. Run linter (ruff check)
6. Run formatter check (ruff format --check)
7. Run type checker (mypy app/)
8. Run unit tests with coverage (pytest tests/unit/)
9. Start testcontainers (PostgreSQL, ClickHouse, Redis)
10. Run Alembic migrations on test DB
11. Run integration tests (pytest tests/integration/)
12. Run worker tests (pytest tests/workers/)
13. Upload coverage to Codecov
14. Comment coverage % on PR
```

**On tag push (`release.yaml`):**

```
1. Build Docker images (API + worker)
2. Push to GitHub Container Registry + Docker Hub
3. Create GitHub Release with changelog
```

**Migration check (`migration-check.yaml`):**

```
1. Run `alembic check` to verify no model changes without migration
2. Fails PR if models changed but no new migration file
```

### 16.3 Docker Build

**API Dockerfile (multi-stage):**

Stage 1 — Builder:
- Base: `python:3.12-slim`
- Install uv
- Copy `pyproject.toml`, `uv.lock` → install dependencies (cached layer)
- Copy source code

Stage 2 — Runtime:
- Base: `python:3.12-slim`
- Copy installed packages from builder
- Copy application code
- Non-root user
- Expose port 8000
- CMD: `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4`

**Worker Dockerfile:**
- Same base as API
- CMD: `celery -A app.workers.celery_app worker --loglevel=info --concurrency=4`

**Beat Dockerfile (or combined):**
- CMD: `celery -A app.workers.celery_app beat --loglevel=info`

**Image size target:** ~150MB (Python slim base + dependencies)

### 16.4 Docker Compose (Local Development)

**Services:**
- `api` — preto-api with auto-reload (uvicorn --reload)
- `worker` — Celery worker with auto-reload (watchfiles)
- `beat` — Celery Beat scheduler
- `postgres` — PostgreSQL 15 (port 5432)
- `clickhouse` — ClickHouse single-node (port 8123/9000)
- `redis` — Redis 7 (port 6379)
- `mailpit` — Local email testing (catches all sent emails, web UI on port 8025)

---

## 17. Deployment

### 17.1 Deployment Targets

| Target | When | How |
|---|---|---|
| **Local dev** | Development | `docker-compose up` or `make dev` |
| **Staging** | Pre-production | Kubernetes on same cluster |
| **Production** | Launch | Kubernetes on AWS EKS or GCP GKE |

### 17.2 Kubernetes Architecture

```
┌─────────────────────────────────────────────────┐
│                  Kubernetes Cluster              │
│                                                  │
│  ┌──────────────┐   ┌──────────────┐            │
│  │ API Pods     │   │ Worker Pods  │            │
│  │ (3-10, HPA)  │   │ (2-4)        │            │
│  └──────┬───────┘   └──────┬───────┘            │
│         │                   │                    │
│  ┌──────┴───────┐   ┌──────┴───────┐            │
│  │ API Service  │   │ Beat Pod     │            │
│  │ (ClusterIP)  │   │ (1 replica)  │            │
│  └──────┬───────┘   └──────────────┘            │
│         │                                        │
│  ┌──────┴───────┐                                │
│  │ Ingress      │   api.preto.ai                │
│  └──────────────┘                                │
└─────────────────────────────────────────────────┘
         │
    ┌────┴────┐  ┌──────────┐  ┌───────┐
    │ RDS PG  │  │ClickHouse│  │ElastiC│
    │(multi-AZ)│ │ (cluster) │  │ Redis │
    └─────────┘  └──────────┘  └───────┘
```

**API Deployment:**
- Replicas: 3 (min) to 10 (max) via HPA
- Resources: 256Mi request, 1Gi limit memory; 200m request, 1 CPU limit
- Liveness: `GET /api/v1/health` every 15s
- Readiness: `GET /api/v1/health` every 5s
- Startup: 60s grace period (wait for DB connections)

**Worker Deployment:**
- Replicas: 2-4 (fixed, not HPA — Celery manages task distribution)
- Resources: 512Mi request, 2Gi limit (recommendation task can be memory-intensive for large workspaces)
- No liveness/readiness probes (worker doesn't serve HTTP)
- Celery's own heartbeat mechanism detects dead workers

**Beat Deployment:**
- Replicas: 1 (exactly one — Beat must not run multiple instances)
- Resources: 128Mi request, 256Mi limit (lightweight scheduler)

### 17.3 Environment-Specific Config

| Setting | Dev | Staging | Production |
|---|---|---|---|
| Debug | true | false | false |
| Log level | DEBUG | INFO | INFO |
| Workers (uvicorn) | 1 (auto-reload) | 2 | 4 |
| Celery workers | 1 | 2 | 4 |
| PostgreSQL | local container | RDS staging | RDS multi-AZ |
| ClickHouse | local container | staging cluster | prod cluster |
| Redis | local container | ElastiCache | ElastiCache cluster |
| Email | mailpit (local) | SendGrid (sandbox) | SendGrid (production) |
| Stripe | test keys | test keys | live keys |
| Sentry | disabled | enabled | enabled |
| API replicas | 1 | 2 | 3-10 (HPA) |

### 17.4 Secrets Management

- **Development:** `.env` file (gitignored)
- **Staging/Production:** Kubernetes Secrets, optionally synced from AWS Secrets Manager or Vault
- **Secrets needed:** `POSTGRES_DSN`, `REDIS_URL`, `SECRET_KEY`, `AES_KEY`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `SENDGRID_API_KEY`, `SENTRY_DSN`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_SECRET`

---

## 18. Observability & Monitoring

### 18.1 Structured Logging (structlog)

Every log entry is JSON with base fields:

```
{
  "timestamp": "2026-02-13T10:30:00.123Z",
  "level": "info",
  "event": "request_completed",
  "request_id": "uuid",
  "user_id": "uuid",
  "workspace_id": "uuid",
  "method": "GET",
  "path": "/api/v1/dashboard/kpis",
  "status_code": 200,
  "duration_ms": 234,
  "cache_hit": true
}
```

**Log levels:**
- `DEBUG`: SQL queries (dev only), cache hit/miss, task progress
- `INFO`: Request completion, task completion, auth events, admin actions
- `WARN`: Rate limit approach, slow queries (>2s), failed email delivery
- `ERROR`: Unhandled exceptions, ClickHouse timeout, Stripe errors, task failures

### 18.2 Metrics (Prometheus)

**Auto-instrumented by `prometheus-fastapi-instrumentator`:**
- `http_requests_total` — counter by method, path, status
- `http_request_duration_seconds` — histogram by method, path
- `http_requests_in_progress` — gauge

**Custom metrics:**

| Metric | Type | Labels | Description |
|---|---|---|---|
| `api_auth_events_total` | Counter | `event` (signup/login/refresh/failed) | Auth activity |
| `api_recommendations_generated_total` | Counter | `type`, `severity` | Recommendations created |
| `api_alerts_fired_total` | Counter | `type` | Alert notifications sent |
| `api_clickhouse_query_duration_seconds` | Histogram | `query_name` | ClickHouse query latency |
| `api_cache_operations_total` | Counter | `operation` (hit/miss/set/invalidate) | Redis cache activity |
| `api_celery_task_duration_seconds` | Histogram | `task_name`, `status` | Background task timing |
| `api_active_workspaces` | Gauge | — | Workspaces with activity in last 24h |
| `api_stripe_events_total` | Counter | `event_type`, `status` | Stripe webhook processing |

### 18.3 Alerting Rules

| Alert | Condition | Severity |
|---|---|---|
| **High API error rate** | 5xx rate > 1% over 5min | Critical |
| **Slow dashboard queries** | p99 > 5s on `/dashboard/*` | Warning |
| **ClickHouse timeout** | Health check fails | Critical |
| **Celery task backlog** | Pending tasks > 100 | Warning |
| **Celery task failure** | Task failure rate > 5% over 1h | Critical |
| **Beat scheduler down** | No heartbeat for 10 min | Critical |
| **Database connections exhausted** | Pool usage > 90% | Warning |
| **Stripe webhook failures** | Failed webhook processing > 0 | Warning |

### 18.4 Health Endpoint

**`GET /api/v1/health`**

```
{
  "status": "ok",
  "version": "1.0.0",
  "checks": {
    "postgres": { "status": "ok", "latency_ms": 2 },
    "clickhouse": { "status": "ok", "latency_ms": 5 },
    "redis": { "status": "ok", "latency_ms": 1 },
    "celery": { "status": "ok", "active_workers": 4 }
  }
}
```

---

## 19. Performance Optimization

### 19.1 Critical Path Optimization

| Endpoint | Target | Strategy |
|---|---|---|
| `GET /dashboard/kpis` | < 2s | Redis cache (60s TTL) + materialized view |
| `GET /dashboard/spend-over-time` | < 2s | Materialized view + date range partition pruning |
| `GET /usage/by-model` | < 3s | Materialized view with GROUP BY model |
| `GET /logs` (paginated) | < 2s | ClickHouse ORDER BY partition key + LIMIT/OFFSET |
| `GET /logs/{id}` (single) | < 500ms | Direct lookup by preto_request_id |
| `GET /recommendations` | < 1s | PostgreSQL (small table, indexed) + Redis cache |
| `POST /auth/login` | < 500ms | bcrypt is intentionally slow (~200ms). Acceptable. |

### 19.2 ClickHouse Query Optimization

- **Always filter by `workspace_id`** first (it's in the ORDER BY, so ClickHouse skips irrelevant granules)
- **Always filter by `timestamp`** range (partition pruning by month)
- **Use materialized views** for aggregation queries (avoid scanning raw data)
- **Avoid `SELECT *`** — select only needed columns
- **Use `LIMIT` everywhere** — never return unbounded results
- **Use `LowCardinality`** for low-cardinality string columns (model, provider, status, environment)
- **Avoid `LIKE '%...'`** — use full-text search indexes or bloom filter for prompt search

### 19.3 PostgreSQL Optimization

- **Connection pooling:** SQLAlchemy async pool, 20 connections
- **Indexed queries:** All WHERE clauses hit indexes (workspace_id, user_id, status, email)
- **Eager loading:** Use `selectinload` for relationships when needed (e.g., workspace → members)
- **Pagination:** LIMIT/OFFSET for simple cases. Cursor-based pagination if needed later.

### 19.4 API Response Optimization

- **Pagination everywhere:** No endpoint returns unbounded data
- **Sparse responses:** Only include fields the frontend needs (separate list vs detail schemas)
- **Gzip compression:** Enabled at Nginx/Ingress level
- **Cache headers:** `Cache-Control: no-cache` for authenticated API responses (browser shouldn't cache)

---

## 20. Development Workflow

### 20.1 First-Time Setup

```
1. Clone the repo
2. Install uv (Python package manager): curl -LsSf https://astral.sh/uv/install.sh | sh
3. Run `make install` (creates venv, installs dependencies)
4. Copy `.env.example` → `.env` (fill in local config)
5. Run `docker-compose up -d` (starts PostgreSQL, ClickHouse, Redis, Mailpit)
6. Run `make migrate` (creates tables)
7. Run `make seed` (inserts test user, workspace, pricing data)
8. Run `make dev` (starts API with auto-reload on port 8000)
9. Run `make worker` in second terminal (starts Celery worker)
10. Open http://localhost:8000/docs → FastAPI interactive docs
11. Open http://localhost:8025 → Mailpit (view sent emails)
```

### 20.2 Daily Development

```
1. docker-compose up -d (if containers aren't running)
2. make dev (starts API with auto-reload)
3. make worker (in second terminal — only if working on background tasks)
4. Write code → save → auto-reload picks up changes
5. Open http://localhost:8000/docs → test endpoints interactively
6. Write tests alongside code
7. make test (run unit tests, fast feedback loop)
8. make lint (catch issues before PR)
9. make typecheck (catch type errors)
```

### 20.3 Creating a New Endpoint

Step-by-step for adding a new endpoint:

```
1. Define Pydantic schemas in app/schemas/{domain}.py
   → Request schema (input validation)
   → Response schema (output shape)

2. Add repository method in app/repositories/{relevant}_repo.py
   → Write the database query (PostgreSQL or ClickHouse)

3. Add service method in app/services/{domain}_service.py
   → Business logic, orchestration, calling repo

4. Add route in app/api/v1/{domain}.py
   → FastAPI route decorator
   → Wire dependencies (auth, workspace, etc.)
   → Call service, return response

5. Register route in app/api/v1/router.py (if new file)

6. Write unit test in tests/unit/test_{domain}_service.py
   → Mock repo, test business logic

7. Write integration test in tests/integration/test_{domain}_endpoints.py
   → Full HTTP roundtrip, real database

8. Run: make test && make lint && make typecheck
```

### 20.4 Creating a New Migration

```
1. Modify SQLAlchemy model in app/models/{model}.py
2. Run: make migrate-new MSG="add_column_to_workspaces"
3. Alembic auto-generates migration in migrations/versions/
4. Review generated SQL (Alembic sometimes gets it wrong)
5. Run: make migrate (applies migration to local DB)
6. Test: make test-integration (verify nothing broke)
```

### 20.5 PR Checklist

- [ ] Unit tests pass (`make test`)
- [ ] Integration tests pass (`make test-integration`)
- [ ] Linter passes (`make lint`)
- [ ] Type checker passes (`make typecheck`)
- [ ] Coverage didn't decrease
- [ ] New migration included if models changed
- [ ] Pydantic schemas defined for all new request/response types
- [ ] RBAC permissions enforced on write endpoints
- [ ] Error responses follow standard format
- [ ] CHANGELOG.md updated for user-facing changes

---

## 21. Migration Path — Adding Features

### 21.1 Adding Anthropic Provider (Phase 1B)

| Component | Change Required |
|---|---|
| `model_pricing` table | Add Anthropic model entries |
| `stored_provider_keys` | Support `provider: "anthropic"` |
| `analytics_repo` | ClickHouse queries already filter by `provider` column — no change needed |
| Dashboard/Usage endpoints | Already support multi-provider data — `provider` shows up in breakdowns |
| Recommendation engine | Add Anthropic-specific rules (e.g., Haiku vs Sonnet downgrade) |
| API key test endpoint | Add Anthropic key validation (call Anthropic API) |
| `pricing_service` | Add Anthropic pricing to config |

### 21.2 Adding ML-Powered Recommendations (Phase 2)

| Component | Change Required |
|---|---|
| `recommendation_engine.py` | Add ML-based rules alongside existing rule-based ones |
| New dependency | `scikit-learn`, `pandas` for clustering + forecasting |
| New task | `ml_recommendation_task` — heavier compute, runs weekly not nightly |
| Worker resources | Increase memory limit for ML workload |
| Response schemas | Add `confidence_score` field to recommendation detail |

### 21.3 Adding Webhooks (Phase 2, Business Tier)

| Component | Change Required |
|---|---|
| New model | `webhook_endpoints` table (workspace_id, url, events, secret) |
| New service | `webhook_service.py` — delivery, retry, signature |
| New task | `webhook_delivery_task` — async delivery with HMAC signing |
| Alert engine | Add webhook as notification channel |
| Settings API | New CRUD endpoints for webhook management |
| Plan check | Enforce Business tier requirement |

---

*End of preto-api technical blueprint.*
