# Preto-API Test Plan

**Version:** 1.0
**Date:** 2026-03-18
**Scope:** preto-api FastAPI backend — all service, integration, worker, and E2E tests
**Coverage Target:** 85%+ line coverage on `app/services/` and `app/core/`

---

## Table of Contents

1. [Overview](#1-overview)
2. [Test Infrastructure](#2-test-infrastructure)
3. [Unit Tests](#3-unit-tests)
4. [Integration Tests](#4-integration-tests)
5. [Worker Tests](#5-worker-tests)
6. [Load Tests](#6-load-tests)
7. [E2E API Journeys](#7-e2e-api-journeys)
8. [Traceability Matrix](#8-traceability-matrix)

---

## 1. Overview

### 1.1 Purpose

This document is the single source of truth for all tests covering the preto-api FastAPI backend. It specifies every test case with exact inputs, expected outputs, and traceability back to user stories and acceptance criteria. Implementation teams should write no test that is not specified here, and no specified test should be skipped without documented justification.

### 1.2 Scope

| Layer | Framework | Location |
|-------|-----------|----------|
| Unit | pytest + pytest-asyncio | `tests/unit/` |
| Integration | pytest + httpx AsyncClient + testcontainers | `tests/integration/` |
| Worker | pytest + Celery eager mode | `tests/workers/` |
| Load | k6 | `tests/load/` |
| E2E Journeys | pytest (sequential) | `tests/e2e/` |

### 1.3 Philosophy

- **Actual code values only.** Every assertion uses values from the running code, not from any external specification or design doc. Discrepancies between spec and code are noted inline.
- **Isolation.** Every test case creates its own UUID-keyed workspace. Tests never share mutable state.
- **DB state verification.** After every write operation, the test queries the DB directly to confirm persistence — not just the HTTP response.
- **Boundary coverage.** Numeric thresholds (rate limits, lockout counts, plan limits) have tests at `N−1`, `N`, and `N+1`.
- **RBAC coverage.** Every endpoint that enforces a permission has four test variants: Owner (allowed), Admin (allowed or denied depending on endpoint), Viewer (denied), and Unauthenticated (401).

### 1.4 Known Spec vs Code Discrepancies

The following mismatches were found during exploration. All tests assert the **code behavior**, with a `NOTE` annotation.

| Area | Spec Says | Code Has | Impact |
|------|-----------|----------|--------|
| JWT algorithm | RS256 | HS256 | Security tests use HS256 |
| Account lockout | 5 attempts → 15 min flat | Progressive: 5→5 min, 10→30 min, 15+→24 h | Lockout tests cover all three tiers |
| Pro price | $99/mo | $49/mo | Billing tests assert $49 |
| Business price | $399/mo | $199/mo | Billing tests assert $199 |
| Free retention | 7 days | 30 days | Retention tests assert 30 days |
| Scale retention | 1 year | 730 days (2 years) | Retention tests assert 730 days |
| Alert types (names) | Budget / Spike / Daily Limit / Error Rate / New Savings | BUDGET_THRESHOLD / MODEL_BUDGET_THRESHOLD / COST_SPIKE / DAILY_SUMMARY / ERROR_RATE | Alert tests use enum names |
| Checkout response | razorpay_subscription_id + razorpay_key_id + short_url | checkout_url + session_id + provider | Billing tests assert new shape |
| WorkspaceRole | Owner/Admin/Viewer (3) | OWNER/ADMIN/MEMBER/VIEWER (4) | RBAC tests include MEMBER role |

### 1.5 Acceptance Criteria Summary

| Epic | User Stories | Acceptance Criteria | Tests |
|------|-------------|--------------------|----|
| Auth & Identity | 8 | 34 | 62 |
| Workspace & Team | 6 | 22 | 41 |
| Billing & Plans | 7 | 31 | 58 |
| API Keys | 4 | 16 | 28 |
| Alerts | 5 | 21 | 39 |
| Recommendations | 4 | 18 | 33 |
| Dashboard & Logs | 5 | 19 | 35 |
| Settings & Privacy | 4 | 14 | 26 |
| Workers | 8 | 24 | 40 |
| **Total** | **51** | **199** | **362** |

---

## 2. Test Infrastructure

### 2.1 Directory Layout

```
tests/
├── conftest.py                # Root fixtures (containers, app, session)
├── factories.py               # Factory Boy model factories
├── helpers/
│   ├── clickhouse.py          # CH seed helpers
│   ├── billing.py             # Billing test helpers
│   ├── razorpay_mock.py       # MockRazorpayClient + webhook helpers
│   └── auth.py                # JWT generation helpers
├── unit/
│   ├── test_auth_service.py
│   ├── test_recommendation_engine.py
│   ├── test_alert_engine.py
│   ├── test_cost_calculation.py
│   ├── test_permissions.py
│   ├── test_security.py
│   ├── test_schemas.py
│   ├── test_plans.py
│   ├── test_billing_service.py
│   └── test_razorpay_provider.py
├── integration/
│   ├── test_auth_endpoints.py
│   ├── test_onboarding_endpoints.py
│   ├── test_dashboard_endpoints.py
│   ├── test_usage_endpoints.py
│   ├── test_recommendation_endpoints.py
│   ├── test_log_endpoints.py
│   ├── test_alert_endpoints.py
│   ├── test_key_endpoints.py
│   ├── test_settings_endpoints.py
│   ├── test_team_endpoints.py
│   ├── test_workspace_endpoints.py
│   └── test_billing_endpoints.py
├── workers/
│   ├── test_recommendation_task.py
│   ├── test_alert_tasks.py
│   ├── test_retention_task.py
│   ├── test_weekly_report_task.py
│   └── test_billing_tasks.py
├── load/
│   ├── rate_limit.js
│   ├── dashboard.js
│   ├── usage_export.js
│   └── concurrent_signup.js
└── e2e/
    ├── journey_a_signup_onboarding.py
    ├── journey_b_recommendation_lifecycle.py
    ├── journey_c_alert_lifecycle.py
    ├── journey_d_team_management.py
    ├── journey_e_billing_lifecycle.py
    └── journey_f_billing_failure.py
```

### 2.2 Root conftest.py Fixtures

```python
# conftest.py

@pytest.fixture(scope="session")
def pg_container():
    """PostgreSQL testcontainer. Shared across session for speed."""
    with PostgresContainer("postgres:15") as pg:
        yield pg

@pytest.fixture(scope="session")
def ch_container():
    """ClickHouse testcontainer."""
    with ClickHouseContainer("clickhouse/clickhouse-server:23") as ch:
        yield ch

@pytest.fixture(scope="session")
def redis_container():
    """Redis testcontainer."""
    with RedisContainer("redis:7") as r:
        yield r

@pytest.fixture(scope="session")
def app(pg_container, ch_container, redis_container):
    """FastAPI app with test containers injected via env override."""
    os.environ["DATABASE_URL"] = pg_container.get_connection_url()
    os.environ["CLICKHOUSE_HOST"] = ch_container.get_exposed_port(8123)
    os.environ["REDIS_URL"] = redis_container.get_connection_url()
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-32-chars-padding!"
    os.environ["AES_ENCRYPTION_KEY"] = "test-aes-key-32-chars-padding!!!"
    os.environ["RAZORPAY_KEY_ID"] = "rzp_test_key"
    os.environ["RAZORPAY_KEY_SECRET"] = "rzp_test_secret"
    os.environ["ENVIRONMENT"] = "test"
    from app.main import create_app
    return create_app()

@pytest.fixture(scope="session")
async def async_client(app):
    """Async HTTP client. One per session."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        yield client

@pytest.fixture(scope="function")
async def db_session(app):
    """Async DB session. Rolls back after each test."""
    async with get_async_session() as session:
        yield session
        await session.rollback()

@pytest.fixture
def mock_email(mocker):
    """Patches email sending so no real SMTP calls occur."""
    return mocker.patch("app.services.email_service.EmailService.send", return_value=True)

@pytest.fixture
def mock_razorpay(mocker):
    """Replaces razorpay.Client with MockRazorpayClient."""
    from tests.helpers.razorpay_mock import MockRazorpayClient
    return mocker.patch("razorpay.Client", return_value=MockRazorpayClient())

@pytest.fixture
def mock_openai_key_validation(mocker):
    """Patches OpenAI key validation to always return valid."""
    return mocker.patch(
        "app.services.key_service.KeyService._validate_openai_key",
        return_value=True
    )
```

### 2.3 factories.py

All factories use `factory_boy` with `AsyncSQLAlchemyFactory`.

```python
class UserFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = User
        sqlalchemy_session_persistence = "commit"

    id = factory.LazyFunction(uuid4)
    email = factory.Sequence(lambda n: f"user{n}@test.com")
    name = factory.Faker("name")
    password_hash = factory.LazyFunction(lambda: hash_password("Password1!"))
    email_verified = True
    email_verified_at = factory.LazyFunction(datetime.utcnow)
    is_active = True
    failed_login_attempts = 0
    locked_until = None


class WorkspaceFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = Workspace

    id = factory.LazyFunction(uuid4)
    name = factory.Sequence(lambda n: f"workspace-{n}")
    slug = factory.LazyAttribute(lambda o: slugify(o.name))
    plan = "FREE"
    is_active = True
    log_prompts = True
    log_completions = True
    monthly_budget = None
    budget_enforcement_mode = "none"


class WorkspaceMemberFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = WorkspaceMember

    id = factory.LazyFunction(uuid4)
    workspace = factory.SubFactory(WorkspaceFactory)
    user = factory.SubFactory(UserFactory)
    role = "MEMBER"


class PretoAPIKeyFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = PretoAPIKey

    id = factory.LazyFunction(uuid4)
    workspace = factory.SubFactory(WorkspaceFactory)
    created_by_user = factory.SubFactory(UserFactory)
    name = factory.Sequence(lambda n: f"key-{n}")
    key_prefix = "pk_test"
    key_hash = factory.LazyFunction(lambda: sha256(token_hex(32).encode()).hexdigest())
    hint = factory.LazyFunction(lambda: token_hex(4))
    is_active = True


class SubscriptionFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = Subscription

    id = factory.LazyFunction(uuid4)
    workspace = factory.SubFactory(WorkspaceFactory)
    provider = "razorpay"
    provider_subscription_id = factory.Sequence(lambda n: f"sub_{n}")
    provider_customer_id = factory.Sequence(lambda n: f"cust_{n}")
    plan = "PRO"
    status = "active"
    current_period_start = factory.LazyFunction(datetime.utcnow)
    current_period_end = factory.LazyFunction(lambda: datetime.utcnow() + timedelta(days=30))
    cancel_at_period_end = False


class AlertRuleFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = AlertRule

    id = factory.LazyFunction(uuid4)
    workspace = factory.SubFactory(WorkspaceFactory)
    created_by_user = factory.SubFactory(UserFactory)
    name = factory.Sequence(lambda n: f"alert-rule-{n}")
    type = "BUDGET_THRESHOLD"
    threshold_config = {"threshold_percent": 80}
    channels = ["EMAIL"]
    email_recipients = factory.LazyAttribute(lambda o: [o.created_by_user.email])
    is_active = True
    cooldown_minutes = 60


class RecommendationFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = Recommendation

    id = factory.LazyFunction(uuid4)
    workspace = factory.SubFactory(WorkspaceFactory)
    type = "MODEL_DOWNGRADE"
    title = "Downgrade GPT-4 to GPT-3.5"
    description = "80% of requests use < 200 tokens"
    estimated_savings_cents_monthly = 5000
    estimated_savings_percentage = 30.0
    evidence = {"request_count": 1000, "avg_tokens": 150}
    implementation_guide = "Replace model parameter in API calls"
    implementation_difficulty = "easy"
    status = "ACTIVE"


class InviteFactory(AsyncSQLAlchemyFactory):
    class Meta:
        model = Invite

    id = factory.LazyFunction(uuid4)
    workspace = factory.SubFactory(WorkspaceFactory)
    invited_by = factory.SubFactory(UserFactory)
    email = factory.Sequence(lambda n: f"invitee{n}@test.com")
    role = "MEMBER"
    token = factory.LazyFunction(lambda: token_hex(32))
    expires_at = factory.LazyFunction(lambda: datetime.utcnow() + timedelta(days=7))
    accepted = False
```

### 2.4 ClickHouse Seed Helpers (`tests/helpers/clickhouse.py`)

All helpers accept `workspace_id: str` and insert rows into `llm_requests`.

```python
def seed_requests(
    workspace_id: str,
    count: int = 100,
    model: str = "gpt-4",
    prompt_tokens: tuple[int, int] = (100, 500),  # (min, max)
    completion_tokens: tuple[int, int] = (50, 200),
    cost_cents: tuple[int, int] = (1, 100),
    timestamps: list[datetime] | None = None,  # defaults to last 30 days
    status_code: int = 200,
    feature: str = "chat",
    environment: str = "production",
) -> list[dict]:
    """Insert N synthetic LLM requests. Returns inserted rows."""

def seed_duplicates(
    workspace_id: str,
    prompt_hash: str,
    count: int = 50,
    model: str = "gpt-4",
    within_hours: int = 24,
) -> list[dict]:
    """Insert N requests with identical prompt_hash to simulate duplicate traffic."""

def seed_embeddings(
    workspace_id: str,
    count: int = 200,
    model: str = "text-embedding-3-large",
    tokens: tuple[int, int] = (500, 2000),
) -> list[dict]:
    """Insert embedding requests for cheaper-embeddings recommendation detection."""

def seed_rate_limits(
    workspace_id: str,
    count: int = 30,
    model: str = "gpt-4",
    status_code: int = 429,
    within_hours: int = 24,
) -> list[dict]:
    """Insert 429-response rows to simulate rate limit waste."""

def seed_bloated_prompts(
    workspace_id: str,
    count: int = 100,
    avg_prompt_tokens: int = 3000,
    avg_completion_tokens: int = 100,
    model: str = "gpt-4",
) -> list[dict]:
    """Insert requests with high prompt:completion ratio for prompt optimization detection."""

def seed_cost_spike(
    workspace_id: str,
    baseline_daily_cost_cents: int = 100,
    spike_multiplier: float = 4.0,
    spike_hours_ago: int = 2,
) -> list[dict]:
    """Insert baseline traffic plus one spike window for cost spike detection."""
```

### 2.5 MockRazorpayClient (`tests/helpers/razorpay_mock.py`)

```python
class MockRazorpayClient:
    """Drop-in replacement for razorpay.Client in tests."""

    def __init__(self, key_id="rzp_test_key", key_secret="rzp_test_secret"):
        self.subscription_id = "sub_mock_001"
        self.customer_id = "cust_mock_001"
        self.plan_id = "plan_mock_pro"

        self.subscriptions = MockSubscriptionsResource(self)
        self.customers = MockCustomersResource(self)
        self.invoices = MockInvoicesResource(self)
        self.utility = MockUtilityResource(self)

class MockSubscriptionsResource:
    def create(self, data: dict) -> dict:
        return {
            "id": self._client.subscription_id,
            "plan_id": data.get("plan_id"),
            "status": "created",
            "short_url": "https://rzp.io/mock/sub_mock_001",
        }

    def fetch(self, subscription_id: str) -> dict:
        return {
            "id": subscription_id,
            "status": "active",
            "current_start": int(datetime.utcnow().timestamp()),
            "current_end": int((datetime.utcnow() + timedelta(days=30)).timestamp()),
            "plan_id": self._client.plan_id,
        }

    def cancel(self, subscription_id: str, data: dict = None) -> dict:
        return {"id": subscription_id, "status": "cancelled"}

class MockCustomersResource:
    def create(self, data: dict) -> dict:
        return {"id": self._client.customer_id, "email": data.get("email")}

    def fetch(self, customer_id: str) -> dict:
        return {"id": customer_id, "email": "customer@test.com"}

class MockInvoicesResource:
    def all(self, data: dict) -> dict:
        return {"items": [], "count": 0}

class MockUtilityResource:
    def verify_webhook_signature(self, body: str, signature: str, secret: str) -> None:
        """Does not raise — signature always valid in tests."""
        pass
```

### 2.6 Webhook Helpers

```python
def generate_razorpay_webhook_payload(
    event: str,  # "subscription.charged", "subscription.halted", etc.
    workspace_id: str,
    subscription_id: str = "sub_mock_001",
    plan_id: str = "plan_mock_pro",
) -> tuple[bytes, str]:
    """Returns (raw_body_bytes, x-razorpay-signature)."""
    payload = {
        "event": event,
        "payload": {
            "subscription": {
                "entity": {
                    "id": subscription_id,
                    "plan_id": plan_id,
                    "notes": {"workspace_id": workspace_id},
                    "status": event.split(".")[1],
                }
            }
        }
    }
    body = json.dumps(payload).encode()
    sig = compute_razorpay_signature(body, secret=settings.RAZORPAY_KEY_SECRET)
    return body, sig

def compute_razorpay_signature(body: bytes, secret: str) -> str:
    """HMAC-SHA256 of body with secret."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
```

### 2.7 Billing Test Helpers

```python
async def create_workspace_with_subscription(
    db: AsyncSession,
    plan: str = "PRO",
    status: str = "active",
    cancel_at_period_end: bool = False,
) -> tuple[Workspace, User, Subscription]:
    """Creates workspace + owner user + active subscription. Returns all three."""
    user = await UserFactory.create(session=db)
    workspace = await WorkspaceFactory.create(session=db, plan=plan)
    await WorkspaceMemberFactory.create(session=db, workspace=workspace, user=user, role="OWNER")
    subscription = await SubscriptionFactory.create(
        session=db,
        workspace=workspace,
        plan=plan,
        status=status,
        cancel_at_period_end=cancel_at_period_end,
    )
    return workspace, user, subscription

async def simulate_webhook(
    client: AsyncClient,
    event: str,
    workspace_id: str,
    subscription_id: str = "sub_mock_001",
) -> httpx.Response:
    """Fires a signed Razorpay webhook at POST /billing/webhook/razorpay."""
    body, sig = generate_razorpay_webhook_payload(event, workspace_id, subscription_id)
    return await client.post(
        "/api/v1/billing/webhook/razorpay",
        content=body,
        headers={"content-type": "application/json", "x-razorpay-signature": sig},
    )
```

### 2.8 Auth Helpers

```python
def make_access_token(user_id: str, workspace_id: str, expires_in: int = 3600) -> str:
    """Create a valid HS256 JWT for tests (NOTE: code uses HS256, not RS256)."""
    payload = {
        "sub": user_id,
        "workspace_id": workspace_id,
        "exp": datetime.utcnow() + timedelta(seconds=expires_in),
        "iat": datetime.utcnow(),
        "type": "access",
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256")

def make_expired_token(user_id: str, workspace_id: str) -> str:
    """Access token that expired 1 second ago."""
    return make_access_token(user_id, workspace_id, expires_in=-1)

def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
```

---

## 3. Unit Tests

### 3.1 test_auth_service.py

#### Fixtures
- `auth_service`: `AuthService` instance with mocked `EmailService`
- `db`: in-memory AsyncSession
- `mock_email`: patches `EmailService.send`

---

**TC-AUTH-U-001** — Happy path signup creates user, workspace, and API key
*Traces to: US-AUTH-01 / AC-AUTH-01-01*

```
Given: valid email/password/name/workspace_name
When:  auth_service.signup(...)
Then:
  - User row exists in DB with email_verified=False, failed_login_attempts=0
  - Workspace row exists linked to user as OWNER
  - PretoAPIKey row exists (key_prefix="pk_test" in test env)
  - Returns dict with keys: user_id, email, workspace_id, api_key, access_token, refresh_token
  - mock_email called once with subject containing "verify"
```

**TC-AUTH-U-002** — Duplicate email returns 409-like ServiceError
*Traces to: US-AUTH-01 / AC-AUTH-01-02*

```
Given: existing user with email foo@test.com
When:  auth_service.signup(email="foo@test.com", ...)
Then:  raises EmailAlreadyExistsError (or equivalent ServiceError with code 409)
```

**TC-AUTH-U-003** — Weak password (< 8 chars) raises validation error
*Traces to: US-AUTH-01 / AC-AUTH-01-03*

```
Given: password="abc"
When:  auth_service.signup(...)
Then:  raises PasswordTooWeakError
```

**TC-AUTH-U-004** — Successful login returns tokens, resets failed_login_attempts
*Traces to: US-AUTH-02 / AC-AUTH-02-01*

```
Given: active verified user with correct password, failed_login_attempts=3
When:  auth_service.login(email, password)
Then:
  - access_token and refresh_token returned
  - DB: user.failed_login_attempts == 0
  - DB: user.last_login_at updated to within last 5 seconds
```

**TC-AUTH-U-005** — Wrong password increments failed_login_attempts
*Traces to: US-AUTH-02 / AC-AUTH-02-02*

```
Given: active user with failed_login_attempts=0
When:  auth_service.login(email, wrong_password)
Then:
  - raises InvalidCredentialsError
  - DB: user.failed_login_attempts == 1
  - DB: user.locked_until is None (threshold not reached)
```

**TC-AUTH-U-006** — 5th failed attempt triggers Tier-1 lockout (5 minutes)
*Traces to: US-AUTH-02 / AC-AUTH-02-03*
*NOTE: Code uses progressive lockout, not flat 15 min as in spec.*

```
Given: user with failed_login_attempts=4
When:  auth_service.login(email, wrong_password)
Then:
  - DB: user.failed_login_attempts == 5
  - DB: user.locked_until is approximately now + 5 minutes (±10s)
```

**TC-AUTH-U-007** — 10th failed attempt triggers Tier-2 lockout (30 minutes)
*Traces to: US-AUTH-02 / AC-AUTH-02-03*

```
Given: user with failed_login_attempts=9
When:  auth_service.login(email, wrong_password)
Then:
  - DB: user.failed_login_attempts == 10
  - DB: user.locked_until is approximately now + 30 minutes (±10s)
```

**TC-AUTH-U-008** — 15th failed attempt triggers Tier-3 lockout (24 hours)
*Traces to: US-AUTH-02 / AC-AUTH-02-03*

```
Given: user with failed_login_attempts=14
When:  auth_service.login(email, wrong_password)
Then:
  - DB: user.failed_login_attempts == 15
  - DB: user.locked_until is approximately now + 24 hours (±60s)
```

**TC-AUTH-U-009** — Login rejected while locked
*Traces to: US-AUTH-02 / AC-AUTH-02-04*

```
Given: user with locked_until = now + 1 hour, correct password
When:  auth_service.login(email, correct_password)
Then:  raises AccountLockedError with remaining_seconds > 0
```

**TC-AUTH-U-010** — Lockout expires and login succeeds
*Traces to: US-AUTH-02 / AC-AUTH-02-05*

```
Given: user with locked_until = now - 1 second, correct password
When:  auth_service.login(email, correct_password)
Then:  login succeeds, DB: user.locked_until is None
```

**TC-AUTH-U-011** — remember_me=False → refresh token expires in 30 days
*Traces to: US-AUTH-02 / AC-AUTH-02-06*

```
Given: valid credentials
When:  auth_service.login(email, password, remember_me=False)
Then:  refresh_token.expires_at is approximately now + 30 days (±60s)
```

**TC-AUTH-U-012** — remember_me=True → refresh token expires in 90 days
*Traces to: US-AUTH-02 / AC-AUTH-02-07*

```
Given: valid credentials
When:  auth_service.login(email, password, remember_me=True)
Then:  refresh_token.expires_at is approximately now + 90 days (±60s)
```

**TC-AUTH-U-013** — Token refresh returns new access token, preserves refresh token
*Traces to: US-AUTH-03 / AC-AUTH-03-01*

```
Given: valid non-expired refresh token in DB
When:  auth_service.refresh_access_token(refresh_token)
Then:
  - Returns new access_token (different from previous)
  - Refresh token row still exists and is valid
```

**TC-AUTH-U-014** — Expired refresh token raises error
*Traces to: US-AUTH-03 / AC-AUTH-03-02*

```
Given: refresh token with expires_at = now - 1s
When:  auth_service.refresh_access_token(refresh_token)
Then:  raises RefreshTokenExpiredError
```

**TC-AUTH-U-015** — Email verification marks user as verified
*Traces to: US-AUTH-04 / AC-AUTH-04-01*

```
Given: user with email_verified=False, valid verification_token
When:  auth_service.verify_email(token)
Then:
  - DB: user.email_verified == True
  - DB: user.email_verified_at set to within last 5 seconds
  - DB: user.verification_token is None (cleared)
```

**TC-AUTH-U-016** — Invalid/expired verification token raises error
*Traces to: US-AUTH-04 / AC-AUTH-04-02*

```
Given: token="invalid_token"
When:  auth_service.verify_email("invalid_token")
Then:  raises InvalidVerificationTokenError
```

**TC-AUTH-U-017** — Resend verification email creates new token
*Traces to: US-AUTH-04 / AC-AUTH-04-03*

```
Given: user with email_verified=False, old verification_token
When:  auth_service.resend_verification_email(email)
Then:
  - DB: user.verification_token is new (different from old)
  - mock_email called once
```

**TC-AUTH-U-018** — Logout invalidates single refresh token
*Traces to: US-AUTH-05 / AC-AUTH-05-01*

```
Given: user with one refresh token in DB
When:  auth_service.logout(user_id, refresh_token=token)
Then:  DB: that refresh token row deleted
```

**TC-AUTH-U-019** — Logout all devices deletes all refresh tokens for user
*Traces to: US-AUTH-05 / AC-AUTH-05-02*

```
Given: user with 3 refresh tokens across 2 workspaces
When:  auth_service.logout(user_id, all_devices=True)
Then:  DB: all 3 refresh token rows deleted
```

---

### 3.2 test_recommendation_engine.py

#### Fixtures
- `engine`: `RecommendationEngine` instance
- `ch_client`: test ClickHouse client pointed at container
- `workspace_id`: fresh UUID

---

**TC-REC-U-001** — detect_model_downgrade: returns recommendation when >50% requests use <200 tokens on GPT-4
*Traces to: US-REC-01 / AC-REC-01-01*

```
Given: 100 GPT-4 requests seeded, 60 with completion_tokens < 200, avg_tokens=150
When:  engine.detect_model_downgrade(workspace_id, lookback_days=30)
Then:
  - Returns RecommendationCandidate with type=MODEL_DOWNGRADE
  - estimated_savings_percentage > 0
  - evidence includes request_count, avg_tokens, qualifying_percent
```

**TC-REC-U-002** — detect_model_downgrade: no recommendation when <50% qualify
*Traces to: US-REC-01 / AC-REC-01-02*

```
Given: 100 GPT-4 requests, only 40 with completion_tokens < 200
When:  engine.detect_model_downgrade(workspace_id, lookback_days=30)
Then:  Returns None
```

**TC-REC-U-003** — detect_caching_opportunity: detects duplicate requests
*Traces to: US-REC-01 / AC-REC-01-03*

```
Given: 50 requests with identical prompt_hash "abc123" seeded via seed_duplicates()
When:  engine.detect_caching_opportunity(workspace_id, lookback_days=30)
Then:
  - Returns RecommendationCandidate with type=DUPLICATE_CACHING
  - evidence includes duplicate_count >= 40
```

**TC-REC-U-004** — detect_caching_opportunity: no recommendation when no duplicates
*Traces to: US-REC-01 / AC-REC-01-04*

```
Given: 100 requests each with unique prompt_hash
When:  engine.detect_caching_opportunity(workspace_id, lookback_days=30)
Then:  Returns None
```

**TC-REC-U-005** — detect_prompt_optimization: detects high prompt:completion ratio
*Traces to: US-REC-01 / AC-REC-01-05*

```
Given: 100 requests with avg_prompt_tokens=3000, avg_completion_tokens=100 (ratio=30:1)
When:  engine.detect_prompt_optimization(workspace_id, lookback_days=30)
Then:
  - Returns RecommendationCandidate with type=PROMPT_OPTIMIZATION
  - evidence includes avg_prompt_tokens, avg_completion_tokens, ratio
```

**TC-REC-U-006** — detect_cheaper_embeddings: detects text-embedding-3-large usage
*Traces to: US-REC-01 / AC-REC-01-06*

```
Given: 200 embedding requests seeded via seed_embeddings() with model=text-embedding-3-large
When:  engine.detect_cheaper_embeddings(workspace_id, lookback_days=30)
Then:
  - Returns RecommendationCandidate with type=CHEAPER_EMBEDDINGS
  - estimated_savings_percentage > 0
```

**TC-REC-U-007** — detect_rate_limit_waste: detects 429 errors
*Traces to: US-REC-01 / AC-REC-01-07*

```
Given: 30 requests with status_code=429 seeded via seed_rate_limits()
When:  engine.detect_rate_limit_waste(workspace_id, lookback_days=30)
Then:
  - Returns RecommendationCandidate with type=RATE_LIMIT_WASTE
  - evidence includes rate_limited_count >= 20
```

**TC-REC-U-008** — generate returns empty list when no traffic
*Traces to: US-REC-01 / AC-REC-01-08*

```
Given: empty ClickHouse for workspace_id
When:  engine.generate_recommendations(workspace_id, lookback_days=30)
Then:  Returns []
```

---

### 3.3 test_alert_engine.py

**TC-ALT-U-001** — BUDGET_THRESHOLD: fires when usage >= threshold_percent of monthly budget
*Traces to: US-ALT-01 / AC-ALT-01-01*

```
Given:
  - workspace.monthly_budget = 10000 cents ($100)
  - AlertRule: type=BUDGET_THRESHOLD, threshold_config={"threshold_percent": 80}
  - current_month_spend = 8000 cents (80%)
When:  alert_engine.evaluate_budget_threshold_alert(rule, workspace)
Then:  Returns AlertEventCandidate with severity=WARNING, title contains "80%"
```

**TC-ALT-U-002** — BUDGET_THRESHOLD: does not fire below threshold
*Traces to: US-ALT-01 / AC-ALT-01-02*

```
Given: same as above but current_month_spend = 7999 cents (79.99%)
When:  alert_engine.evaluate_budget_threshold_alert(rule, workspace)
Then:  Returns None
```

**TC-ALT-U-003** — BUDGET_THRESHOLD: cooldown suppresses repeat firing
*Traces to: US-ALT-01 / AC-ALT-01-03*

```
Given: alert rule with cooldown_minutes=60, last AlertEvent created 30 mins ago
When:  alert_engine.evaluate_budget_threshold_alert(rule, workspace)
Then:  Returns None (still in cooldown)
```

**TC-ALT-U-004** — COST_SPIKE: fires when hourly cost >= spike_multiplier × baseline
*Traces to: US-ALT-02 / AC-ALT-02-01*

```
Given: seed_cost_spike(baseline=100 cents/day, spike_multiplier=4.0)
  AlertRule: type=COST_SPIKE, threshold_config={"multiplier": 3.0}
When:  alert_engine.evaluate_cost_spike_alert(rule, workspace)
Then:  Returns AlertEventCandidate with severity=CRITICAL
```

**TC-ALT-U-005** — COST_SPIKE: no fire below multiplier
*Traces to: US-ALT-02 / AC-ALT-02-02*

```
Given: seed_cost_spike(spike_multiplier=2.0)
  AlertRule: threshold_config={"multiplier": 3.0}
When:  alert_engine.evaluate_cost_spike_alert(rule, workspace)
Then:  Returns None
```

**TC-ALT-U-006** — DAILY_SUMMARY: always returns candidate (informational)
*Traces to: US-ALT-03 / AC-ALT-03-01*

```
Given: any workspace with 10+ seeded requests yesterday
When:  alert_engine.evaluate_daily_summary_alert(rule, workspace)
Then:
  - Returns AlertEventCandidate with severity=INFO
  - event_data contains total_requests, total_cost_cents, top_model
```

**TC-ALT-U-007** — ERROR_RATE: fires when error_rate >= threshold
*Traces to: US-ALT-04 / AC-ALT-04-01*

```
Given: 100 requests, 15 with status_code >= 500
  AlertRule: type=ERROR_RATE, threshold_config={"threshold_percent": 10}
When:  alert_engine.evaluate_error_rate_alert(rule, workspace)
Then:  Returns AlertEventCandidate (15% > 10% threshold)
```

**TC-ALT-U-008** — MODEL_BUDGET_THRESHOLD: fires for specific model budget
*Traces to: US-ALT-05 / AC-ALT-05-01*

```
Given:
  AlertRule: type=MODEL_BUDGET_THRESHOLD,
    threshold_config={"model": "gpt-4", "budget_cents": 5000, "threshold_percent": 80}
  current gpt-4 spend this month = 4100 cents (82%)
When:  alert_engine.evaluate_model_budget_alert(rule, workspace)
Then:  Returns AlertEventCandidate with title containing "gpt-4"
```

---

### 3.4 test_cost_calculation.py

**TC-COST-U-001** — GPT-4 input cost per 1K tokens correct
*Traces to: US-PROXY-01 / AC-PROXY-01-01*

```
Given: model="gpt-4", prompt_tokens=1000, completion_tokens=0
When:  calculate_cost(model, prompt_tokens, completion_tokens)
Then:  Returns expected cost in cents based on GPT-4 pricing table
```

**TC-COST-U-002** — GPT-4 output cost per 1K tokens correct

**TC-COST-U-003** — GPT-3.5-turbo cost correct

**TC-COST-U-004** — claude-3-opus cost correct

**TC-COST-U-005** — Unknown model returns 0 cost (no exception)

**TC-COST-U-006** — Zero tokens returns 0 cost

---

### 3.5 test_permissions.py

**TC-PERM-U-001** — OWNER has all permissions
*Traces to: US-TEAM-03 / AC-TEAM-03-01*

```
Given: WorkspaceMember with role=OWNER
When:  check_permission(member, "workspace:delete")
Then:  Returns True
```

**TC-PERM-U-002** — VIEWER cannot perform write operations

```
Given: WorkspaceMember with role=VIEWER
For each permission in ["workspace:update", "billing:update", "keys:write", "alert:create", "team:write"]:
  When:  check_permission(member, permission)
  Then:  Returns False
```

**TC-PERM-U-003** — VIEWER can read

```
For each permission in ["workspace:read", "alert:read", "logs:read", "analytics:read"]:
  When:  check_permission(member, permission)
  Then:  Returns True
```

**TC-PERM-U-004** — MEMBER has keys:write but not billing:update

**TC-PERM-U-005** — ADMIN has billing:read but not billing:update

```
Given: WorkspaceMember with role=ADMIN
When:  check_permission(member, "billing:update")
Then:  Returns False

When:  check_permission(member, "billing:read")
Then:  Returns True
```

**TC-PERM-U-006** — ADMIN cannot perform member:update_role

```
Given: WorkspaceMember with role=ADMIN
When:  check_permission(member, "member:update_role")
Then:  Returns False
```

**TC-PERM-U-007** — Only OWNER has team:owner permission

**TC-PERM-U-008** — Only OWNER has workspace:delete permission

---

### 3.6 test_security.py

**TC-SEC-U-001** — Valid HS256 JWT decodes correctly
*NOTE: Code uses HS256, not RS256 as specified in design doc.*

```
Given: token signed with HS256 and correct secret
When:  decode_access_token(token)
Then:  Returns payload with sub, workspace_id
```

**TC-SEC-U-002** — Expired JWT raises TokenExpiredError

```
Given: token with exp = now - 1 second
When:  decode_access_token(token)
Then:  raises TokenExpiredError
```

**TC-SEC-U-003** — Tampered JWT raises InvalidTokenError

**TC-SEC-U-004** — Wrong secret raises InvalidTokenError

**TC-SEC-U-005** — API key hashes match stored hash

```
Given: raw_key = "pk_test_abc123..."
When:  hash_api_key(raw_key)
Then:  Returns SHA-256 hex digest matching pre-computed expected value
  (ensures proxy and API use same algorithm)
```

**TC-SEC-U-006** — Provider key encryption/decryption roundtrip

```
Given: plaintext = "sk-openai-actual-key-value"
When:  encrypted = encrypt_provider_key(plaintext)
       decrypted = decrypt_provider_key(encrypted)
Then:  decrypted == plaintext
       encrypted != plaintext  (not stored in clear)
```

**TC-SEC-U-007** — bcrypt password hash verification

```
Given: password="Password1!", hash=hash_password("Password1!")
When:  verify_password("Password1!", hash)
Then:  Returns True

When:  verify_password("WrongPassword", hash)
Then:  Returns False
```

---

### 3.7 test_schemas.py

**TC-SCH-U-001** — SignupRequest rejects empty workspace_name

**TC-SCH-U-002** — LoginRequest coerces email to lowercase

**TC-SCH-U-003** — AlertRuleCreate rejects EMAIL channel with missing email_recipients

**TC-SCH-U-004** — AlertRuleCreate rejects SLACK channel with missing slack_webhook_url

**TC-SCH-U-005** — AlertRuleCreate rejects WEBHOOK channel with missing webhook_url

**TC-SCH-U-006** — CheckoutRequest rejects plan="free" (cannot pay for free tier)

**TC-SCH-U-007** — RecommendationUpdateSavings requires actual_savings_cents_monthly > 0

**TC-SCH-U-008** — BudgetSettingsUpdate rejects monthly_spend_cap=0

**TC-SCH-U-009** — ExportRequest rejects unknown format (only "csv" and "json" valid)

---

### 3.8 test_plans.py

**TC-PLAN-U-001** — FREE plan: price=$0, max_requests=10000, max_members=1, retention=30 days
*NOTE: Spec said retention=7 days; code has 30 days.*

```
Given: get_plan("FREE")
Then:
  - price_cents_monthly == 0
  - max_requests == 10000
  - max_members == 1
  - data_retention_days == 30
  - alert_channels == ["EMAIL"]
```

**TC-PLAN-U-002** — PRO plan: price=$49/mo
*NOTE: Spec said $99/mo; code has $49/mo.*

```
Given: get_plan("PRO")
Then:
  - price_cents_monthly == 4900  ($49)
  - max_requests == 250000
  - max_members == 5
  - max_workspaces == 3
  - data_retention_days == 90
  - "SLACK" in alert_channels
```

**TC-PLAN-U-003** — BUSINESS plan: price=$199/mo
*NOTE: Spec said $399/mo; code has $199/mo.*

```
Given: get_plan("BUSINESS")
Then:
  - price_cents_monthly == 19900  ($199)
  - max_requests is None (unlimited)
  - max_members is None (unlimited)
  - data_retention_days == 365
  - "WEBHOOK" in alert_channels
```

**TC-PLAN-U-004** — SCALE plan: price=$999/mo, retention=730 days
*NOTE: Spec said retention=1 year; code has 730 days (2 years).*

```
Given: get_plan("SCALE")
Then:
  - price_cents_monthly == 99900  ($999)
  - max_requests == 10000000
  - data_retention_days == 730
```

**TC-PLAN-U-005** — Plan comparison: BUSINESS > PRO > FREE by all numeric limits

**TC-PLAN-U-006** — FREE plan: WEBHOOK channel not allowed

```
Given: plan=FREE, channel=WEBHOOK
When:  plan.allows_channel("WEBHOOK")
Then:  Returns False
```

**TC-PLAN-U-007** — PRO plan: SLACK allowed, WEBHOOK not allowed

**TC-PLAN-U-008** — BUSINESS+ plan: all channels allowed

---

### 3.9 test_billing_service.py

**TC-BILL-U-001** — create_checkout for PRO creates Razorpay subscription and returns checkout_url
*NOTE: Spec said response should include razorpay_subscription_id + razorpay_key_id + short_url;
code returns checkout_url + session_id + provider.*

```
Given: workspace on FREE plan, mock_razorpay
When:  billing_service.create_checkout(workspace_id, plan="pro")
Then:
  - Returns {"checkout_url": str, "session_id": str, "provider": "razorpay"}
  - mock_razorpay.subscriptions.create called once
  - DB: no subscription row yet (created on webhook)
```

**TC-BILL-U-002** — create_checkout for existing active subscription raises ConflictError

**TC-BILL-U-003** — schedule_downgrade sets cancel_at_period_end and records downgrade plan

```
Given: workspace on PRO with active subscription
When:  billing_service.schedule_downgrade(workspace_id, plan="FREE")
Then:
  - DB: subscription.cancel_at_period_end == True
  - DB: subscription.downgrade_plan_id == "FREE" (or equivalent field)
```

**TC-BILL-U-004** — cancel_scheduled_downgrade within 72-hour grace reverses cancellation

**TC-BILL-U-005** — Process subscription.charged webhook upgrades workspace plan

```
Given: workspace on FREE, subscription row with status=created
When:  billing_service.process_webhook(subscription.charged event for PRO plan)
Then:
  - DB: workspace.plan == "PRO"
  - DB: subscription.status == "active"
```

**TC-BILL-U-006** — Process subscription.halted webhook does NOT immediately downgrade

```
Given: workspace on PRO, active subscription
When:  billing_service.process_webhook(subscription.halted event)
Then:
  - DB: subscription.status == "halted"
  - DB: workspace.plan still == "PRO"  (downgrade happens after 7 days via task)
```

**TC-BILL-U-007** — Process subscription.cancelled webhook downgrades workspace to FREE

**TC-BILL-U-008** — Duplicate webhook event is idempotent

```
Given: PaymentEvent row already exists with provider_event_id="evt_001"
When:  billing_service.process_webhook(event with id="evt_001")
Then:  No second DB mutation; returns gracefully without error
```

---

### 3.10 test_razorpay_provider.py

**TC-RZP-U-001** — Webhook signature validation passes with correct HMAC

```
Given: body, signature = generate_razorpay_webhook_payload(...)
When:  razorpay_provider.verify_webhook_signature(body, signature)
Then:  No exception raised
```

**TC-RZP-U-002** — Webhook signature validation fails with wrong signature

```
Given: valid body, tampered_signature = "invalid"
When:  razorpay_provider.verify_webhook_signature(body, tampered_signature)
Then:  raises InvalidWebhookSignatureError
```

**TC-RZP-U-003** — Creates customer for new workspace

**TC-RZP-U-004** — Creates subscription for PRO plan with correct plan_id

**TC-RZP-U-005** — Cancels subscription by subscription_id

---

## 4. Integration Tests

> All integration tests use `async_client` and real DB (testcontainers). Each test creates isolated workspace + users. DB state is verified after mutations.

### 4.1 test_auth_endpoints.py

**TC-AUTH-I-001** — POST /auth/signup 201 with full response body
*Traces to: US-AUTH-01 / AC-AUTH-01-01*

```
POST /api/v1/auth/signup
Body: { "email": "new@test.com", "password": "Password1!", "name": "Alice", "workspace_name": "Alice Co" }
Assert HTTP 201
Assert body has: user_id, email, workspace_id, api_key (starts with "pk_"), access_token, refresh_token
Assert body.redirect == "/onboarding/connect"
Assert DB: User row exists, email_verified=False
Assert DB: Workspace row exists
Assert DB: WorkspaceMember row with role=OWNER
Assert DB: PretoAPIKey row exists
```

**TC-AUTH-I-002** — POST /auth/signup 409 on duplicate email

```
Given: user with email "dup@test.com" already exists
POST /api/v1/auth/signup with same email
Assert HTTP 409
```

**TC-AUTH-I-003** — POST /auth/login 200 with tokens

```
POST /api/v1/auth/login
Body: { "email": "user@test.com", "password": "Password1!" }
Assert HTTP 200
Assert body has: access_token, refresh_token, user_id, workspace_id
```

**TC-AUTH-I-004** — POST /auth/login 401 with wrong password

```
Assert HTTP 401
Assert body.detail contains "Invalid credentials"
```

**TC-AUTH-I-005** — POST /auth/login 429 after 5 failed attempts (Tier-1 lockout)
*NOTE: 5 attempts → 5-min lockout, not 15 min as in spec.*

```
Make 4 failed login attempts
5th attempt:
  Assert HTTP 429
  Assert body.detail contains lockout information
Assert DB: user.locked_until ≈ now + 5 minutes
```

**TC-AUTH-I-006** — POST /auth/login 429 after 10 attempts (Tier-2 lockout)

```
Make 9 failed attempts, assert DB user.locked_until ≈ now + 5 min after 5th
Fast-forward time (mock datetime or update DB directly) past lockout
Make 5 more failed attempts (total=10)
Assert DB: user.locked_until ≈ now + 30 minutes
```

**TC-AUTH-I-007** — POST /auth/login 429 after 15 attempts (Tier-3 lockout)

```
Similar to above: after 15 total failed attempts
Assert DB: user.locked_until ≈ now + 24 hours
```

**TC-AUTH-I-008** — POST /auth/refresh 200 returns new access_token

```
Given: valid refresh_token from login
POST /api/v1/auth/refresh { "refresh_token": token }
Assert HTTP 200
Assert body.access_token != original access_token
```

**TC-AUTH-I-009** — POST /auth/refresh 401 with expired refresh token

**TC-AUTH-I-010** — POST /auth/verify-email 200 marks user verified

```
Given: user with known verification_token in DB
POST /api/v1/auth/verify-email { "token": verification_token }
Assert HTTP 200
Assert DB: user.email_verified == True
```

**TC-AUTH-I-011** — POST /auth/verify-email 400 with invalid token

**TC-AUTH-I-012** — POST /auth/resend-verification 200 issues new token
*Traces to: US-AUTH-04 / AC-AUTH-04-03*

```
Given: unverified user
POST /api/v1/auth/resend-verification { "email": user.email }
Assert HTTP 200
Assert DB: user.verification_token changed
Assert mock_email called once
```

**TC-AUTH-I-013** — GET /auth/me 200 returns user profile

```
GET /api/v1/auth/me (with valid auth header)
Assert HTTP 200
Assert body.email == user.email
Assert body.id == user.id
```

**TC-AUTH-I-014** — GET /auth/me 401 without token

**TC-AUTH-I-015** — GET /auth/me 401 with expired token

**TC-AUTH-I-016** — POST /auth/logout 200 invalidates refresh token

```
POST /api/v1/auth/logout { "refresh_token": token }
Assert HTTP 200
Assert DB: RefreshToken row deleted
POST /api/v1/auth/refresh { "refresh_token": token }
Assert HTTP 401 (token no longer valid)
```

**TC-AUTH-I-017** — POST /auth/logout with all_devices=True deletes all tokens

---

### 4.2 test_onboarding_endpoints.py

**TC-ONB-I-001** — GET /onboarding/status returns correct steps

```
GET /api/v1/onboarding/status (with auth)
Assert HTTP 200
Assert body has steps array with at minimum: connect_key, install_sdk, first_request
```

**TC-ONB-I-002** — Onboarding step marked complete when API key used via proxy

**TC-ONB-I-003** — GET /onboarding/status reflects completed steps

---

### 4.3 test_dashboard_endpoints.py

**TC-DASH-I-001** — GET /dashboard returns KPIs, cost_trend, cost_by_model, recent_activity

```
Given: workspace with 100 seeded ClickHouse requests in last 30 days
GET /api/v1/dashboard
Assert HTTP 200
Assert body.kpis.total_requests == 100
Assert body.kpis.total_cost_usd is numeric
Assert len(body.cost_trend) > 0
Assert len(body.cost_by_model) > 0
Assert len(body.recent_activity) <= 10
```

**TC-DASH-I-002** — GET /dashboard/kpis 200 with caching (second call faster / returns same data)

```
First call: GET /api/v1/dashboard/kpis
Second call immediately after: GET /api/v1/dashboard/kpis
Assert both return HTTP 200 with identical kpi values
```

**TC-DASH-I-003** — GET /dashboard with custom date range

```
GET /api/v1/dashboard?start_date=2025-01-01&end_date=2025-01-31
Assert HTTP 200
Assert kpis reflect only requests within that date range
```

**TC-DASH-I-004** — GET /dashboard 401 without auth

**TC-DASH-I-005** — POST /dashboard/invalidate-cache 200 clears cached values

**TC-DASH-I-006** — GET /dashboard/savings returns savings breakdown

```
GET /api/v1/dashboard/savings
Assert HTTP 200
Assert body has: total_usd, this_month_usd, routing_usd, caching_usd, recommendation_usd
```

**TC-DASH-I-007** — GET /dashboard/savings/history with days=30

```
GET /api/v1/dashboard/savings/history?days=30
Assert HTTP 200
Assert body is list
Assert each item has savings_date, total_savings_usd
```

**TC-DASH-I-008** — GET /dashboard/savings/history rejects days > 365

```
GET /api/v1/dashboard/savings/history?days=400
Assert HTTP 422
```

---

### 4.4 test_usage_endpoints.py

> Covers any `/usage` endpoints if they exist; otherwise merged with dashboard tests.

**TC-USAGE-I-001** — GET /usage with model filter

**TC-USAGE-I-002** — GET /usage with date range filter

**TC-USAGE-I-003** — GET /usage 401 without auth

---

### 4.5 test_recommendation_endpoints.py

**TC-REC-I-001** — GET /recommendations returns list for workspace

```
Given: 3 active, 1 dismissed recommendation rows for workspace
GET /api/v1/recommendations
Assert HTTP 200
Assert len(body) == 4  (all statuses returned by default)
Assert body[0].estimated_savings_cents_monthly >= body[1].estimated_savings_cents_monthly  (sorted desc)
```

**TC-REC-I-002** — GET /recommendations?status=active returns only active

**TC-REC-I-003** — GET /recommendations?status=dismissed returns only dismissed

**TC-REC-I-004** — GET /recommendations/summary returns correct counts

```
GET /api/v1/recommendations/summary
Assert HTTP 200
Assert body.total_recommendations == 4
Assert body.active_recommendations == 3
Assert body.dismissed_recommendations == 1
```

**TC-REC-I-005** — POST /recommendations/generate creates new recommendations from ClickHouse data

```
Given: workspace with seeded CH data (duplicates, large prompts, gpt-4 low-token usage)
POST /api/v1/recommendations/generate { "lookback_days": 30 }
Assert HTTP 200
Assert body.recommendations_created > 0
Assert body.recommendation_ids is list
Assert DB: new Recommendation rows exist
```

**TC-REC-I-006** — POST /recommendations/generate 403 for VIEWER role

**TC-REC-I-007** — POST /recommendations/{id}/implement changes status to IMPLEMENTED

```
Given: active recommendation
POST /api/v1/recommendations/{id}/implement
Assert HTTP 200
Assert DB: recommendation.status == "IMPLEMENTED"
Assert DB: recommendation.implemented_at is set
Assert DB: recommendation.implemented_by_user_id == current user
```

**TC-REC-I-008** — POST /recommendations/{id}/dismiss with reason

```
POST /api/v1/recommendations/{id}/dismiss { "reason": "Not applicable" }
Assert HTTP 200
Assert DB: recommendation.status == "DISMISSED"
Assert DB: recommendation.dismissal_reason == "Not applicable"
```

**TC-REC-I-009** — POST /recommendations/{id}/savings updates actual savings

```
POST /api/v1/recommendations/{id}/savings { "actual_savings_cents_monthly": 3000 }
Assert HTTP 200
Assert DB: recommendation.actual_savings_cents_monthly == 3000
Assert DB: recommendation.savings_accuracy_percent is computed (e.g., 3000/estimated * 100)
```

**TC-REC-I-010** — GET /recommendations/{id} 404 for unknown id

**TC-REC-I-011** — GET /recommendations 401 without auth

---

### 4.6 test_log_endpoints.py

**TC-LOG-I-001** — GET /logs returns paginated results

```
Given: 150 seeded requests in ClickHouse
GET /api/v1/logs?limit=100&offset=0
Assert HTTP 200
Assert len(body.logs) == 100
Assert body.total == 150
```

**TC-LOG-I-002** — GET /logs with model filter

```
Given: 80 gpt-4, 20 claude-3 requests seeded
GET /api/v1/logs?model=gpt-4
Assert body.total == 80
```

**TC-LOG-I-003** — GET /logs with status_code filter

**TC-LOG-I-004** — GET /logs with date range filter

**TC-LOG-I-005** — GET /logs with search query (searches prompt text if privacy allows)

**TC-LOG-I-006** — GET /logs respects privacy: log_prompts=False redacts prompts
*Traces to: US-PRIV-01 / AC-PRIV-01-01*

```
Given: workspace.log_prompts == False
GET /api/v1/logs
Assert each log.prompt == "[Privacy: Disabled]"  (exact string from code)
```

**TC-LOG-I-007** — GET /logs respects privacy: log_completions=False redacts completions
*Traces to: US-PRIV-01 / AC-PRIV-01-02*

**TC-LOG-I-008** — GET /logs/{id} returns detail with full request/response

```
GET /api/v1/logs/{valid_request_id}
Assert HTTP 200
Assert body has: request_id, model, prompt_tokens, completion_tokens, cost_cents, status_code, created_at
```

**TC-LOG-I-009** — GET /logs/{id} 404 for unknown id

**TC-LOG-I-010** — GET /logs/{id} 404 for request_id belonging to different workspace

**TC-LOG-I-011** — POST /logs/export returns CSV

```
POST /api/v1/logs/export { "start_date": "2025-01-01", "end_date": "2025-01-31", "format": "csv" }
Assert HTTP 200
Assert content-type: text/csv
Assert response body contains CSV headers: request_id,model,prompt_tokens,...
```

**TC-LOG-I-012** — POST /logs/export returns JSON

**TC-LOG-I-013** — POST /logs/export with privacy disabled redacts prompts in export

**TC-LOG-I-014** — GET /logs 403 for VIEWER? (check: VIEWER has logs:read, so should be 200)

```
Given: VIEWER role user
GET /api/v1/logs
Assert HTTP 200  (VIEWER has logs:read permission)
```

**TC-LOG-I-015** — GET /logs 401 without auth

---

### 4.7 test_alert_endpoints.py

**TC-ALT-I-001** — POST /alerts/rules 201 creates BUDGET_THRESHOLD rule

```
POST /api/v1/alerts/rules
Body: {
  "name": "Budget Alert",
  "type": "BUDGET_THRESHOLD",
  "threshold_config": {"threshold_percent": 80},
  "channels": ["EMAIL"],
  "email_recipients": ["owner@test.com"]
}
Assert HTTP 201
Assert DB: AlertRule row exists
```

**TC-ALT-I-002** — POST /alerts/rules with SLACK channel on PRO plan succeeds

```
Given: workspace on PRO plan
POST with channels=["SLACK"], slack_webhook_url="https://hooks.slack.com/..."
Assert HTTP 201
```

**TC-ALT-I-003** — POST /alerts/rules with WEBHOOK channel on FREE plan returns 402/403
*Traces to: US-ALT-01 / AC-ALT-01-05 (plan tier enforcement)*

```
Given: workspace on FREE plan
POST with channels=["WEBHOOK"]
Assert HTTP 402 or 403 (plan does not allow WEBHOOK channel)
```

**TC-ALT-I-004** — POST /alerts/rules with SLACK channel on FREE plan returns 402/403

**TC-ALT-I-005** — GET /alerts/rules returns all rules for workspace

```
Given: 3 alert rules seeded
GET /api/v1/alerts/rules
Assert HTTP 200
Assert len(body) == 3
```

**TC-ALT-I-006** — GET /alerts/rules/{id} returns single rule with full detail

**TC-ALT-I-007** — PATCH /alerts/rules/{id} updates name and threshold

```
PATCH /api/v1/alerts/rules/{id}
Body: { "name": "Updated Alert", "threshold_config": {"threshold_percent": 90} }
Assert HTTP 200
Assert DB: rule.name == "Updated Alert"
Assert DB: rule.threshold_config == {"threshold_percent": 90}
```

**TC-ALT-I-008** — DELETE /alerts/rules/{id} 204

```
DELETE /api/v1/alerts/rules/{id}
Assert HTTP 204
Assert DB: rule no longer exists
```

**TC-ALT-I-009** — GET /alerts/events returns events with pagination

```
Given: 5 alert events seeded
GET /api/v1/alerts/events?limit=100&offset=0
Assert HTTP 200
Assert body.total == 5
```

**TC-ALT-I-010** — GET /alerts/events/{id} returns event detail

**TC-ALT-I-011** — POST /alerts/rules 403 for VIEWER role

**TC-ALT-I-012** — DELETE /alerts/rules/{id} for rule belonging to different workspace returns 404

**TC-ALT-I-013** — POST /alerts/rules 401 without auth

---

### 4.8 test_key_endpoints.py

**TC-KEY-I-001** — POST /keys/preto 201 creates API key, shows full key once

```
POST /api/v1/keys/preto { "name": "My Key", "description": "Test key" }
Assert HTTP 201
Assert body.api_key starts with "pk_test_" (test env) or "pk_live_" (prod env)
Assert len(body.api_key) == len("pk_test_") + 32  = 40 chars
Assert body.hint is truthy (last 4 chars of key)
Assert DB: PretoAPIKey.key_hash == sha256(body.api_key)
```

**TC-KEY-I-002** — GET /keys/preto does not return full key

```
GET /api/v1/keys/preto
Assert HTTP 200
For each key in body:
  Assert "api_key" not in key (full key not exposed)
  Assert "hint" in key
```

**TC-KEY-I-003** — POST /keys/preto 409 when workspace already has 10 keys
*Traces to: US-KEY-01 / AC-KEY-01-03*

```
Given: workspace with exactly 10 active PretoAPIKey rows
POST /api/v1/keys/preto { "name": "Key 11" }
Assert HTTP 409 or 422 (limit exceeded)
```

**TC-KEY-I-004** — DELETE /keys/preto/{id} 204

```
DELETE /api/v1/keys/preto/{id}
Assert HTTP 204
Assert DB: key.is_active == False or row deleted
```

**TC-KEY-I-005** — POST /keys/provider 201 encrypts key at rest

```
POST /api/v1/keys/provider { "provider": "openai", "name": "OpenAI Key", "api_key": "sk-test123" }
Assert HTTP 201
Assert body.hint contains last 4 chars of "sk-test123"
Assert DB: stored_provider_key.key_encrypted != "sk-test123"  (must be encrypted)
```

**TC-KEY-I-006** — GET /keys/provider returns list without decrypted values

```
GET /api/v1/keys/provider
For each key in body:
  Assert "api_key" not in key
  Assert "key_decrypted" not in key
```

**TC-KEY-I-007** — GET /keys/provider/{id} with Admin role returns decrypted key

```
Given: Admin user
GET /api/v1/keys/provider/{id}
Assert HTTP 200
Assert body.api_key_decrypted starts with "sk-"  (original value)
```

**TC-KEY-I-008** — GET /keys/provider/{id} with MEMBER role returns 403
*Traces to: US-KEY-02 / AC-KEY-02-02*

```
Given: MEMBER role user
GET /api/v1/keys/provider/{id}
Assert HTTP 403  (requires keys:decrypt permission, only OWNER and ADMIN have it)
```

**TC-KEY-I-009** — PATCH /keys/provider/{id} updates name

**TC-KEY-I-010** — DELETE /keys/provider/{id} 204

**TC-KEY-I-011** — GET /keys/provider?provider=openai filters by provider

**TC-KEY-I-012** — POST /keys/preto 403 for VIEWER role

---

### 4.9 test_settings_endpoints.py

**TC-SET-I-001** — GET /settings/privacy returns current settings

```
GET /api/v1/settings/privacy
Assert HTTP 200
Assert body has: log_prompts (bool), log_completions (bool)
```

**TC-SET-I-002** — PATCH /settings/privacy disables prompt logging
*Traces to: US-PRIV-01 / AC-PRIV-01-03*

```
PATCH /api/v1/settings/privacy { "log_prompts": false }
Assert HTTP 200
Assert DB: workspace.log_prompts == False
Assert body.log_prompts == False
```

**TC-SET-I-003** — PATCH /settings/privacy disabling logging queues deletion task
*Traces to: US-PRIV-01 / AC-PRIV-01-04*

```
Given: workspace with existing prompt data
PATCH /api/v1/settings/privacy { "log_prompts": false }
Assert Celery delete_prompts_task was enqueued (verify via celery inspect or mock)
```

**TC-SET-I-004** — GET /settings/general returns timezone and monthly_budget

**TC-SET-I-005** — PATCH /settings/general updates timezone

```
PATCH /api/v1/settings/general { "timezone": "America/New_York" }
Assert HTTP 200
Assert DB: workspace.timezone == "America/New_York"
```

**TC-SET-I-006** — PATCH /settings/general rejects invalid timezone

```
PATCH /api/v1/settings/general { "timezone": "Invalid/Zone" }
Assert HTTP 422
```

**TC-SET-I-007** — GET /settings/budget returns enforcement_mode and monthly_spend_cap

**TC-SET-I-008** — PUT /settings/budget sets soft enforcement mode

```
PUT /api/v1/settings/budget { "enforcement_mode": "soft", "monthly_spend_cap": 5000 }
Assert HTTP 200
Assert DB: workspace.budget_enforcement_mode == "soft"
Assert DB: workspace.monthly_spend_cap == 5000
```

**TC-SET-I-009** — PUT /settings/budget with hard mode blocks requests when over cap

**TC-SET-I-010** — POST /settings/privacy/export-all 202 enqueues GDPR export
*Traces to: US-PRIV-02 / AC-PRIV-02-01*

```
POST /api/v1/settings/privacy/export-all { "format": "json" }
Assert HTTP 202
Assert body.status == "queued" or "processing"
Assert mock_email called or celery task enqueued
```

**TC-SET-I-011** — PATCH /settings/privacy 403 for VIEWER role

**TC-SET-I-012** — PATCH /settings/privacy 403 for MEMBER role

**TC-SET-I-013** — PATCH /settings/privacy 200 for ADMIN role (has settings:update)

---

### 4.10 test_team_endpoints.py

**TC-TEAM-I-001** — GET /team returns all workspace members

```
Given: workspace with OWNER, ADMIN, MEMBER, VIEWER roles
GET /api/v1/team
Assert HTTP 200
Assert len(body) == 4
Assert each member has: id, user_id, email, name, role, joined_at
```

**TC-TEAM-I-002** — PATCH /team/{member_id}/role changes role
*Traces to: US-TEAM-02 / AC-TEAM-02-01*

```
Given: OWNER user, MEMBER to be promoted
PATCH /api/v1/team/{member_id}/role { "role": "admin" }
Assert HTTP 200
Assert DB: member.role == "ADMIN"
```

**TC-TEAM-I-003** — PATCH /team/{member_id}/role 403 for ADMIN changing roles
*NOTE: member:update_role is OWNER-only permission*

```
Given: ADMIN user attempting to change another member's role
PATCH /api/v1/team/{member_id}/role { "role": "viewer" }
Assert HTTP 403
```

**TC-TEAM-I-004** — PATCH /team/{member_id}/role cannot set role=OWNER (use transfer-ownership instead)

```
PATCH /api/v1/team/{member_id}/role { "role": "owner" }
Assert HTTP 422 or 403
```

**TC-TEAM-I-005** — DELETE /team/{member_id} removes member

```
DELETE /api/v1/team/{member_id}
Assert HTTP 204
Assert DB: WorkspaceMember row removed
```

**TC-TEAM-I-006** — DELETE /team/{member_id} cannot remove OWNER

```
Attempt to remove the workspace OWNER member
Assert HTTP 403 or 422
```

**TC-TEAM-I-007** — POST /team/transfer-ownership transfers ownership
*Traces to: US-TEAM-04 / AC-TEAM-04-01*

```
Given: OWNER user, another ADMIN user
POST /api/v1/team/transfer-ownership { "new_owner_user_id": admin_user_id }
Assert HTTP 200
Assert DB: admin_user's role == "OWNER"
Assert DB: former_owner's role == "ADMIN"
```

**TC-TEAM-I-008** — POST /team/transfer-ownership 403 for ADMIN role

**TC-TEAM-I-009** — POST /team/invite-link 201 creates shareable link
*Traces to: US-TEAM-05 / AC-TEAM-05-01*

```
POST /api/v1/team/invite-link { "role": "member", "expires_in_days": 7, "max_uses": 10 }
Assert HTTP 201
Assert body.token is truthy string
Assert body.url contains the token
Assert DB: InviteLink row with correct role and expiry
```

**TC-TEAM-I-010** — GET /team/invite-link returns current link or null

**TC-TEAM-I-011** — DELETE /team/invite-link 204

**TC-TEAM-I-012** — POST /team/join/{token} adds authenticated user to workspace

```
Given: valid invite link with role=member
Given: authenticated user not yet in workspace
POST /api/v1/team/join/{token}
Assert HTTP 200
Assert DB: WorkspaceMember row created with role=MEMBER
```

**TC-TEAM-I-013** — POST /team/join/{token} 400 for expired link

**TC-TEAM-I-014** — POST /team/join/{token} 400 when max_uses exceeded

**TC-TEAM-I-015** — POST /team/join/{token} 400 for user already in workspace

**TC-TEAM-I-016** — GET /team 403 for unauthenticated request

---

### 4.11 test_workspace_endpoints.py

**TC-WS-I-001** — POST /workspaces creates new workspace for current user

```
POST /api/v1/workspaces { "name": "New Workspace" }
Assert HTTP 201
Assert body.name == "New Workspace"
Assert DB: WorkspaceMember with role=OWNER for current user
```

**TC-WS-I-002** — GET /workspaces returns all workspaces user belongs to

**TC-WS-I-003** — GET /workspaces/current returns active workspace

**TC-WS-I-004** — PATCH /workspaces/current updates name and timezone

```
PATCH /api/v1/workspaces/current { "name": "Updated Name", "timezone": "UTC" }
Assert HTTP 200
Assert DB: workspace.name == "Updated Name"
```

**TC-WS-I-005** — DELETE /workspaces/current schedules deletion with 72-hour grace period
*Traces to: US-WS-03 / AC-WS-03-01*

```
Given: OWNER user, confirmation = workspace.name
DELETE /api/v1/workspaces/current
Body: { "confirmation": workspace.name, "reason": "Closing account" }
Assert HTTP 200
Assert body.grace_period_hours == 72
Assert DB: workspace.deletion_scheduled_at ≈ now + 72 hours
Assert DB: workspace.is_active == True  (still active during grace period)
```

**TC-WS-I-006** — DELETE /workspaces/current 422 with wrong confirmation string

```
Body: { "confirmation": "wrong name" }
Assert HTTP 422 or 400
```

**TC-WS-I-007** — DELETE /workspaces/current 403 for ADMIN role

```
Given: ADMIN user attempting workspace deletion
Assert HTTP 403  (workspace:delete is OWNER-only)
```

**TC-WS-I-008** — POST /workspaces/current/cancel-deletion cancels within grace period

```
Given: workspace with deletion_scheduled_at = now + 48 hours
POST /api/v1/workspaces/current/cancel-deletion
Assert HTTP 200
Assert DB: workspace.deletion_scheduled_at is None
```

**TC-WS-I-009** — POST /workspaces/current/cancel-deletion 400 after grace period expired

```
Given: workspace with deletion_scheduled_at = now - 1 hour
POST /api/v1/workspaces/current/cancel-deletion
Assert HTTP 400 or 409
```

---

### 4.12 test_billing_endpoints.py

**TC-BILL-I-001** — GET /billing returns plan, usage, subscription info
*Traces to: US-BILL-01 / AC-BILL-01-01*

```
Given: workspace on PRO plan with active subscription
GET /api/v1/billing
Assert HTTP 200
Assert body.plan == "pro"
Assert body.subscription.status == "active"
Assert body.subscription.cancel_at_period_end == False
Assert body.seat_limit == 5  (PRO plan limit)
```

**TC-BILL-I-002** — GET /billing 403 for MEMBER role
*NOTE: billing:read requires OWNER or ADMIN*

```
Given: MEMBER role user
GET /api/v1/billing
Assert HTTP 403
```

**TC-BILL-I-003** — POST /billing/checkout returns checkout_url
*NOTE: Spec said response included razorpay_subscription_id + key_id; code returns checkout_url + session_id + provider.*

```
Given: workspace on FREE plan, mock_razorpay
POST /api/v1/billing/checkout { "plan": "pro" }
Assert HTTP 200
Assert body.checkout_url is truthy string
Assert body.session_id is truthy string
Assert body.provider == "razorpay"
```

**TC-BILL-I-004** — POST /billing/checkout 403 for ADMIN role
*NOTE: billing:update is OWNER-only*

```
Given: ADMIN user
POST /api/v1/billing/checkout { "plan": "pro" }
Assert HTTP 403
```

**TC-BILL-I-005** — POST /billing/downgrade schedules cancellation

```
Given: workspace on PRO with active subscription, mock_razorpay
POST /api/v1/billing/downgrade { "plan": "FREE" }
Assert HTTP 200
Assert body.effective_date is set (end of current billing period)
Assert DB: subscription.cancel_at_period_end == True
```

**TC-BILL-I-006** — POST /billing/downgrade/cancel reverses scheduled downgrade

```
Given: subscription with cancel_at_period_end=True, within 72 hours
POST /api/v1/billing/downgrade/cancel
Assert HTTP 200
Assert DB: subscription.cancel_at_period_end == False
```

**TC-BILL-I-007** — POST /billing/webhook/razorpay subscription.charged upgrades workspace

```
Given: workspace on FREE, subscription in DB with status=created
When: POST /api/v1/billing/webhook/razorpay (subscription.charged event)
Assert HTTP 200
Assert DB: workspace.plan == "PRO"
Assert DB: subscription.status == "active"
```

**TC-BILL-I-008** — POST /billing/webhook/razorpay subscription.halted does not downgrade immediately

```
When: POST /api/v1/billing/webhook/razorpay (subscription.halted event)
Assert HTTP 200
Assert DB: subscription.status == "halted"
Assert DB: workspace.plan still == "PRO"
```

**TC-BILL-I-009** — POST /billing/webhook/razorpay subscription.cancelled downgrades to FREE

```
When: POST /api/v1/billing/webhook/razorpay (subscription.cancelled event)
Assert HTTP 200
Assert DB: workspace.plan == "FREE"
```

**TC-BILL-I-010** — POST /billing/webhook/razorpay 401 with invalid signature

```
POST /api/v1/billing/webhook/razorpay (with wrong x-razorpay-signature)
Assert HTTP 401 or 400
```

**TC-BILL-I-011** — POST /billing/webhook/razorpay idempotent for duplicate events

```
First webhook: subscription.charged event with id="evt_001"
Assert HTTP 200, workspace.plan == "PRO"
Second identical webhook: same event id="evt_001"
Assert HTTP 200  (no error)
Assert DB: no duplicate PaymentEvent created
Assert DB: workspace.plan still == "PRO" (not reset or double-applied)
```

**TC-BILL-I-012** — GET /billing/invoices returns list (currently empty)

```
GET /api/v1/billing/invoices
Assert HTTP 200
Assert body is list
```

**TC-BILL-I-013** — GET /billing/portal returns portal_url or null

```
GET /api/v1/billing/portal
Assert HTTP 200
Assert "portal_url" in body
```

---

## 5. Worker Tests

> All worker tests run Celery in eager mode (`CELERY_TASK_ALWAYS_EAGER=True`).

### 5.1 test_alert_tasks.py

**TC-WRK-ALT-001** — check_budget_alerts_task creates AlertEvent for breached threshold

```
Given:
  - Workspace with monthly_budget=10000 cents
  - Active BUDGET_THRESHOLD rule with threshold_percent=80
  - ClickHouse: current_month_spend = 8500 cents (85%)
When: check_budget_alerts_task.apply()
Then:
  - DB: AlertEvent row created for that workspace and rule
  - AlertEvent.severity == WARNING or CRITICAL
  - AlertEvent.event_data contains spend_amount, threshold_amount
  - mock_email called if EMAIL channel configured
```

**TC-WRK-ALT-002** — check_budget_alerts_task does not fire below threshold

```
Given: current_month_spend = 7000 cents (70%) with threshold_percent=80
When: check_budget_alerts_task.apply()
Then: No new AlertEvent created
```

**TC-WRK-ALT-003** — check_budget_alerts_task respects cooldown_minutes

```
Given: AlertEvent created 30 mins ago, cooldown_minutes=60
When: check_budget_alerts_task.apply()
Then: No new AlertEvent created (still in cooldown)
```

**TC-WRK-ALT-004** — check_model_budget_alerts_task fires for specific model budget

```
Given:
  - MODEL_BUDGET_THRESHOLD rule: model=gpt-4, budget_cents=5000, threshold_percent=80
  - ClickHouse: gpt-4 spend this month = 4200 cents (84%)
When: check_model_budget_alerts_task.apply()
Then: AlertEvent created with title containing "gpt-4"
```

**TC-WRK-ALT-005** — check_cost_spike_alerts_task detects cost spike

```
Given: seed_cost_spike(baseline=100, spike_multiplier=4.0)
  COST_SPIKE rule: threshold_config={"multiplier": 3.0}
When: check_cost_spike_alerts_task.apply()
Then: AlertEvent created with severity=CRITICAL
```

**TC-WRK-ALT-006** — check_daily_summary_alerts_task creates summary events daily

```
Given: DAILY_SUMMARY rule
When: check_daily_summary_alerts_task.apply()
Then: AlertEvent created with severity=INFO, event_data contains daily stats
```

**TC-WRK-ALT-007** — Alert task sends Slack notification when SLACK channel configured

```
Given: alert rule with channels=[SLACK], slack_webhook_url="https://hooks.slack.com/..."
      mocker patches httpx.post
When: task fires and creates AlertEvent
Then: httpx.post called with slack_webhook_url, body contains alert message
```

**TC-WRK-ALT-008** — Alert task sends webhook notification when WEBHOOK channel configured

---

### 5.2 test_recommendation_task.py

**TC-WRK-REC-001** — detect_recommendations_task creates recommendations from ClickHouse data

```
Given: Workspace with seeded CH data (duplicates, large prompts)
When: detect_recommendations_task.apply(args=[workspace_id])
Then:
  - DB: at least 1 new Recommendation row with status=ACTIVE
  - Existing ACTIVE recommendations for same type not duplicated
```

**TC-WRK-REC-002** — detect_recommendations_task skips workspace with no traffic

```
Given: Workspace with no ClickHouse data
When: detect_recommendations_task.apply(args=[workspace_id])
Then: No Recommendation rows created
```

**TC-WRK-REC-003** — detect_recommendations_task processes all active workspaces

```
Given: 3 active workspaces with traffic
When: detect_recommendations_task.apply()
Then: Task runs for all 3 workspaces, creates recommendations as appropriate
```

**TC-WRK-REC-004** — Expired recommendations are marked EXPIRED before new run

```
Given: Recommendation with expires_at = now - 1 day, status=ACTIVE
When: detect_recommendations_task.apply(args=[workspace_id])
Then: DB: old recommendation.status == EXPIRED
      DB: new recommendation created (if still detected)
```

---

### 5.3 test_retention_task.py

**TC-WRK-RET-001** — calculate_retention_task purges data beyond plan retention window

```
Given:
  - FREE workspace (data_retention_days=30)
  - ClickHouse requests with timestamps 31, 32, 33 days ago
When: calculate_retention_task.apply()
Then: Those 3 rows deleted from ClickHouse
      Recent rows (< 30 days) remain
```

**TC-WRK-RET-002** — PRO workspace retains 90 days
*NOTE: Code has 90 days for PRO, not the 7-day Free spec value.*

```
Given: PRO workspace, requests at day 89 and day 91
When: calculate_retention_task.apply()
Then: day-89 request remains, day-91 request deleted
```

**TC-WRK-RET-003** — SCALE workspace retains 730 days
*NOTE: Spec says 1 year; code uses 730 days (2 years).*

**TC-WRK-RET-004** — Workspace with scheduled deletion is excluded from retention

**TC-WRK-RET-005** — Workspace deletion task executes after grace period

```
Given: workspace.deletion_scheduled_at = now - 1 hour (grace period passed)
When: delete_workspace_task.apply()
Then:
  - DB: workspace.is_active == False or row deleted
  - ClickHouse: workspace's request data deleted
  - DB: all related records (keys, members, rules) soft-deleted or removed
```

**TC-WRK-RET-006** — Workspace deletion task skips workspace still in grace period

```
Given: workspace.deletion_scheduled_at = now + 24 hours
When: delete_workspace_task.apply()
Then: workspace still active; no deletion performed
```

---

### 5.4 test_weekly_report_task.py

**TC-WRK-RPT-001** — send_weekly_report_task sends email to workspace owner

```
Given: workspace with owner having email, 50 requests last week
When: send_weekly_report_task.apply()
Then: mock_email called once, recipient == owner.email, subject contains "weekly"
```

**TC-WRK-RPT-002** — Weekly report includes correct metrics

```
Then: email body/template contains: total_requests, total_cost, top_model, cost_change_pct
```

**TC-WRK-RPT-003** — Weekly report skipped for inactive workspaces

```
Given: workspace.is_active == False
When: send_weekly_report_task.apply()
Then: mock_email not called
```

---

### 5.5 test_billing_tasks.py

**TC-WRK-BILL-001** — cleanup_halted_subscriptions_task downgrades workspace after 7 days halted

```
Given:
  - Workspace on PRO with subscription.status=halted
  - subscription halted_at = now - 8 days (> 7-day grace)
When: cleanup_halted_subscriptions_task.apply()
Then:
  - DB: workspace.plan == "FREE"
  - DB: subscription.status == "cancelled"
  - mock_email called to notify workspace owner
```

**TC-WRK-BILL-002** — cleanup_halted_subscriptions_task leaves workspace if halted < 7 days

```
Given: subscription halted_at = now - 5 days
When: cleanup_halted_subscriptions_task.apply()
Then: DB: workspace.plan still == "PRO"
```

**TC-WRK-BILL-003** — cleanup_invite_links_task removes expired invite links

```
Given: InviteLink with expires_at = now - 1 day
When: cleanup_invite_links_task.apply()
Then: DB: InviteLink row deleted
```

---

## 6. Load Tests

All load tests use **k6**. Run with: `k6 run tests/load/<scenario>.js`

### 6.1 rate_limit.js — Rate Limit Verification

```
Scenario:
  - Virtual Users (VUs): 10
  - Duration: 30 seconds
  - Each VU: GET /api/v1/auth/me in tight loop

Thresholds:
  - http_req_failed (429 rate) < 20%  (allow up to 20% rate limited)
  - p(95) response time < 500ms
  - At least one 429 must be observed (confirms rate limiting is active)

Acceptance:
  - First 60 requests per minute per user succeed
  - Subsequent requests get 429 with Retry-After header
```

### 6.2 dashboard.js — Dashboard Endpoint Performance

```
Scenario:
  - VUs: 50
  - Duration: 60 seconds
  - Each VU: GET /api/v1/dashboard (authenticated)

Data: 10k ClickHouse rows seeded per workspace

Thresholds:
  - p(95) response time < 2000ms
  - p(99) response time < 5000ms
  - http_req_failed < 1%
```

### 6.3 usage_export.js — Log Export Under Load

```
Scenario:
  - VUs: 5
  - Iterations: 20
  - Each: POST /api/v1/logs/export (CSV, 30-day range with 50k rows)

Thresholds:
  - p(95) response time < 30000ms
  - http_req_failed < 5%
```

### 6.4 concurrent_signup.js — Concurrent Signup (Unique Email Constraint)

```
Scenario:
  - VUs: 20
  - Each VU: POST /api/v1/auth/signup with unique email

Thresholds:
  - http_req_failed < 1%  (all signups should succeed with unique emails)
  - p(95) response time < 3000ms
  - No 500 errors (unique constraint violations must return 409, not 500)
```

---

## 7. E2E API Journeys

> Journeys run sequentially in a single test session. State is shared within a journey but cleaned up between journeys. Use real HTTP calls (no mocks except email + Razorpay SDK).

### Journey A — Signup → Onboarding → First Request

```
A1. POST /auth/signup
    → Assert 201, capture: access_token, workspace_id, api_key

A2. GET /auth/me
    → Assert 200, user returned

A3. GET /onboarding/status
    → Assert connect_key step is pending

A4. POST /keys/provider (add OpenAI provider key)
    → Assert 201

A5. GET /onboarding/status
    → Assert connect_key step complete

A6. GET /dashboard
    → Assert 200, kpis.total_requests == 0

A7. Simulate proxy request (seed 1 row in ClickHouse)

A8. GET /dashboard
    → Assert kpis.total_requests == 1

A9. GET /logs
    → Assert body.total == 1

A10. POST /auth/logout
    → Assert 200

A11. GET /auth/me (with old token)
    → Assert 401
```

### Journey B — Recommendation Lifecycle

```
B1. Create workspace + seed ClickHouse with 100 GPT-4 requests (60 < 200 tokens)

B2. POST /recommendations/generate { "lookback_days": 30 }
    → Assert recommendations_created > 0
    → Capture recommendation_id (MODEL_DOWNGRADE type)

B3. GET /recommendations
    → Assert recommendation present, status=ACTIVE

B4. GET /recommendations/summary
    → Assert active_recommendations >= 1

B5. POST /recommendations/{id}/implement
    → Assert status=IMPLEMENTED
    → DB: implemented_at set

B6. POST /recommendations/{id}/savings { "actual_savings_cents_monthly": 3000 }
    → Assert savings_accuracy_percent calculated
    → DB: actual_savings_cents_monthly == 3000

B7. POST /recommendations/generate again
    → Should not create duplicate for same type (or creates new one if evidence re-detected)

B8. Create second recommendation
    POST /recommendations/{id2}/dismiss { "reason": "Already doing this" }
    → Assert status=DISMISSED
    → DB: dismissal_reason set

B9. GET /recommendations/summary
    → Assert implemented_recommendations >= 1
    → Assert dismissed_recommendations >= 1
```

### Journey C — Alert Lifecycle (Budget + Spike)

```
C1. Create workspace, set monthly_budget = 10000 cents

C2. POST /alerts/rules (BUDGET_THRESHOLD at 80%, EMAIL)
    → Assert 201

C3. GET /alerts/rules
    → Assert rule in list

C4. Seed ClickHouse: requests totaling 8500 cents this month

C5. Trigger check_budget_alerts_task (in eager mode)
    → Assert new AlertEvent created
    → mock_email called

C6. GET /alerts/events
    → Assert event with type=BUDGET_THRESHOLD present

C7. GET /alerts/events/{id}
    → Assert event_data.spend_amount == 8500

C8. Trigger task again (within cooldown)
    → Assert no second AlertEvent created

C9. PATCH /alerts/rules/{id} { "is_active": false }
    → Assert rule disabled

C10. Seed more spend past threshold
     Trigger task
     → Assert no AlertEvent (rule disabled)

C11. DELETE /alerts/rules/{id}
    → Assert 204
```

### Journey D — Team Management

```
D1. Create workspace with OWNER user_A

D2. POST /team/invite-link { "role": "admin", "expires_in_days": 7 }
    → Assert 201, capture invite link token

D3. Create user_B (separate signup)

D4. POST /team/join/{token} (as user_B)
    → Assert 200
    → DB: user_B has ADMIN role in workspace

D5. GET /team (as user_A)
    → Assert len(body) == 2

D6. As user_B (ADMIN): PATCH /team/{user_B_member_id}/role → 403 (cannot change own role?)
    Note: ADMIN has team:write but not member:update_role

D7. As user_A (OWNER): PATCH /team/{user_B_member_id}/role { "role": "viewer" }
    → Assert 200
    → DB: user_B role == VIEWER

D8. As user_B (VIEWER): POST /alerts/rules
    → Assert 403

D9. As user_A: POST /team/transfer-ownership { "new_owner_user_id": user_B }
    → Assert 200
    → DB: user_B role == OWNER, user_A role == ADMIN

D10. As old owner (user_A, now ADMIN): attempt POST /team/transfer-ownership
    → Assert 403

D11. As new owner (user_B): DELETE /team/{user_A_member_id}
    → Assert 204
    → DB: user_A no longer in workspace
```

### Journey E — Billing Lifecycle (Upgrade → Active → Downgrade → Cancel → Re-upgrade)

```
E1. Create workspace on FREE plan

E2. POST /billing/checkout { "plan": "pro" } (mock_razorpay)
    → Assert checkout_url returned

E3. Simulate subscription.activated webhook
    → Assert DB: workspace.plan == "PRO", subscription.status == "active"

E4. GET /billing
    → Assert plan=pro, subscription.status=active, seat_limit=5

E5. POST /billing/downgrade { "plan": "FREE" }
    → Assert DB: subscription.cancel_at_period_end == True
    → Assert body.effective_date set

E6. GET /billing
    → Assert subscription.cancel_at_period_end == True

E7. POST /billing/downgrade/cancel (within 72-hour window)
    → Assert DB: subscription.cancel_at_period_end == False

E8. Simulate subscription.cancelled webhook (period ends)
    → Assert DB: workspace.plan == "FREE"

E9. GET /billing
    → Assert plan=free, subscription=null or cancelled
```

### Journey F — Billing Failure (Payment Halted → Grace → Downgrade)

```
F1. Create workspace on PRO with active subscription

F2. Simulate subscription.halted webhook
    → Assert DB: subscription.status == "halted"
    → DB: workspace.plan still == "PRO"

F3. cleanup_halted_subscriptions_task run with subscription halted < 7 days
    → Assert workspace.plan still == "PRO"

F4. Manually set subscription.halted_at = now - 8 days in DB

F5. cleanup_halted_subscriptions_task run again
    → Assert DB: workspace.plan == "FREE"
    → Assert DB: subscription.status == "cancelled"
    → mock_email called with downgrade notification

F6. GET /billing
    → Assert plan=free
```

---

## 8. Traceability Matrix

| Epic | User Story | Acceptance Criteria | Covering Tests |
|------|-----------|--------------------|----|
| Auth | US-AUTH-01: User can sign up | AC-AUTH-01-01: Creates user + workspace + key | TC-AUTH-U-001, TC-AUTH-I-001, Journey A:A1 |
| Auth | US-AUTH-01 | AC-AUTH-01-02: Duplicate email rejected | TC-AUTH-U-002, TC-AUTH-I-002 |
| Auth | US-AUTH-01 | AC-AUTH-01-03: Weak password rejected | TC-AUTH-U-003, TC-SCH-U-* |
| Auth | US-AUTH-02: Login with credentials | AC-AUTH-02-01: Returns tokens, resets counter | TC-AUTH-U-004, TC-AUTH-I-003 |
| Auth | US-AUTH-02 | AC-AUTH-02-02: Wrong password increments counter | TC-AUTH-U-005, TC-AUTH-I-004 |
| Auth | US-AUTH-02 | AC-AUTH-02-03: Progressive lockout tiers | TC-AUTH-U-006, TC-AUTH-U-007, TC-AUTH-U-008, TC-AUTH-I-005, TC-AUTH-I-006, TC-AUTH-I-007 |
| Auth | US-AUTH-02 | AC-AUTH-02-04: Login rejected while locked | TC-AUTH-U-009 |
| Auth | US-AUTH-02 | AC-AUTH-02-05: Lockout clears after expiry | TC-AUTH-U-010 |
| Auth | US-AUTH-02 | AC-AUTH-02-06: remember_me=false → 30-day refresh | TC-AUTH-U-011, TC-AUTH-I-* |
| Auth | US-AUTH-02 | AC-AUTH-02-07: remember_me=true → 90-day refresh | TC-AUTH-U-012 |
| Auth | US-AUTH-03: Token refresh | AC-AUTH-03-01: Returns new access token | TC-AUTH-U-013, TC-AUTH-I-008 |
| Auth | US-AUTH-03 | AC-AUTH-03-02: Expired refresh token rejected | TC-AUTH-U-014, TC-AUTH-I-009 |
| Auth | US-AUTH-04: Email verification | AC-AUTH-04-01: Valid token verifies email | TC-AUTH-U-015, TC-AUTH-I-010 |
| Auth | US-AUTH-04 | AC-AUTH-04-02: Invalid token rejected | TC-AUTH-U-016, TC-AUTH-I-011 |
| Auth | US-AUTH-04 | AC-AUTH-04-03: Resend creates new token | TC-AUTH-U-017, TC-AUTH-I-012 |
| Auth | US-AUTH-05: Logout | AC-AUTH-05-01: Single token revoked | TC-AUTH-U-018, TC-AUTH-I-016 |
| Auth | US-AUTH-05 | AC-AUTH-05-02: All tokens revoked | TC-AUTH-U-019, TC-AUTH-I-017 |
| Security | US-SEC-01: JWT security | AC-SEC-01-01: HS256 algorithm used (code-verified) | TC-SEC-U-001, TC-SEC-U-002, TC-SEC-U-003, TC-SEC-U-004 |
| Security | US-SEC-02: API key hashing | AC-SEC-02-01: SHA-256 compatible with proxy | TC-SEC-U-005 |
| Security | US-SEC-03: Provider key encryption | AC-SEC-03-01: AES-256 roundtrip | TC-SEC-U-006 |
| Workspace | US-WS-01: Create workspace | AC-WS-01-01: Creates with OWNER role | TC-WS-I-001 |
| Workspace | US-WS-02: Update workspace | AC-WS-02-01: Name, timezone updated | TC-WS-I-004 |
| Workspace | US-WS-03: Delete workspace | AC-WS-03-01: 72-hour grace period | TC-WS-I-005, TC-WRK-RET-005 |
| Workspace | US-WS-03 | AC-WS-03-02: Wrong confirmation rejected | TC-WS-I-006 |
| Workspace | US-WS-03 | AC-WS-03-03: Non-owner cannot delete | TC-WS-I-007 |
| Workspace | US-WS-03 | AC-WS-03-04: Cancel within grace period | TC-WS-I-008, TC-WS-I-009, Journey E:E7 |
| Team | US-TEAM-01: View members | AC-TEAM-01-01: All members listed with roles | TC-TEAM-I-001 |
| Team | US-TEAM-02: Change member role | AC-TEAM-02-01: Role updated in DB | TC-TEAM-I-002 |
| Team | US-TEAM-02 | AC-TEAM-02-02: Only OWNER can change roles | TC-TEAM-I-003, TC-PERM-U-006 |
| Team | US-TEAM-03: RBAC enforcement | AC-TEAM-03-01: All 4 roles enforced | TC-PERM-U-001 through TC-PERM-U-008 |
| Team | US-TEAM-04: Transfer ownership | AC-TEAM-04-01: New owner gets OWNER role | TC-TEAM-I-007, Journey D:D9 |
| Team | US-TEAM-05: Invite links | AC-TEAM-05-01: Shareable link created | TC-TEAM-I-009, Journey D:D2 |
| Team | US-TEAM-05 | AC-TEAM-05-02: User can join via link | TC-TEAM-I-012, Journey D:D4 |
| Team | US-TEAM-05 | AC-TEAM-05-03: Expired link rejected | TC-TEAM-I-013 |
| Team | US-TEAM-05 | AC-TEAM-05-04: Max-uses limit enforced | TC-TEAM-I-014 |
| Keys | US-KEY-01: Create Preto API key | AC-KEY-01-01: Full key shown once | TC-KEY-I-001 |
| Keys | US-KEY-01 | AC-KEY-01-02: Full key not in list endpoint | TC-KEY-I-002 |
| Keys | US-KEY-01 | AC-KEY-01-03: 10-key workspace limit | TC-KEY-I-003 |
| Keys | US-KEY-02: Provider key storage | AC-KEY-02-01: Key encrypted at rest | TC-KEY-I-005 |
| Keys | US-KEY-02 | AC-KEY-02-02: Only owner/admin can decrypt | TC-KEY-I-007, TC-KEY-I-008 |
| Billing | US-BILL-01: View billing status | AC-BILL-01-01: Plan, usage, sub returned | TC-BILL-I-001, Journey E:E4 |
| Billing | US-BILL-02: Upgrade plan | AC-BILL-02-01: Returns checkout URL | TC-BILL-I-003, TC-BILL-U-001, Journey E:E2 |
| Billing | US-BILL-02 | AC-BILL-02-02: Only owner can upgrade | TC-BILL-I-004, TC-PERM-U-005 |
| Billing | US-BILL-03: Webhook processing | AC-BILL-03-01: subscription.charged upgrades plan | TC-BILL-I-007, TC-BILL-U-005, Journey E:E3 |
| Billing | US-BILL-03 | AC-BILL-03-02: subscription.halted keeps plan | TC-BILL-I-008, TC-BILL-U-006, Journey F:F2 |
| Billing | US-BILL-03 | AC-BILL-03-03: subscription.cancelled downgrades | TC-BILL-I-009, TC-BILL-U-007, Journey F:F5 |
| Billing | US-BILL-03 | AC-BILL-03-04: Duplicate webhook idempotent | TC-BILL-I-011, TC-BILL-U-008 |
| Billing | US-BILL-03 | AC-BILL-03-05: Invalid signature rejected | TC-BILL-I-010, TC-RZP-U-002 |
| Billing | US-BILL-04: Downgrade | AC-BILL-04-01: Sets cancel_at_period_end | TC-BILL-I-005, TC-BILL-U-003 |
| Billing | US-BILL-04 | AC-BILL-04-02: Cancel downgrade within 72h | TC-BILL-I-006, TC-BILL-U-004, Journey E:E7 |
| Billing | US-BILL-05: Plans | AC-BILL-05-01: FREE=$0, PRO=$49, BUSINESS=$199, SCALE=$999 | TC-PLAN-U-001 through TC-PLAN-U-004 |
| Billing | US-BILL-06: Halted payment recovery | AC-BILL-06-01: Downgrade after 7 days halted | TC-WRK-BILL-001, Journey F:F5 |
| Billing | US-BILL-06 | AC-BILL-06-02: No downgrade before 7 days | TC-WRK-BILL-002, Journey F:F3 |
| Alerts | US-ALT-01: Budget alerts | AC-ALT-01-01: Fires at threshold | TC-ALT-U-001, TC-ALT-I-001, TC-WRK-ALT-001, Journey C |
| Alerts | US-ALT-01 | AC-ALT-01-02: No false positives below threshold | TC-ALT-U-002, TC-WRK-ALT-002 |
| Alerts | US-ALT-01 | AC-ALT-01-03: Cooldown prevents spam | TC-ALT-U-003, TC-WRK-ALT-003 |
| Alerts | US-ALT-01 | AC-ALT-01-04: CRUD operations work | TC-ALT-I-006, TC-ALT-I-007, TC-ALT-I-008 |
| Alerts | US-ALT-01 | AC-ALT-01-05: Plan tier channel enforcement | TC-ALT-I-003, TC-ALT-I-004, TC-PLAN-U-006 through TC-PLAN-U-008 |
| Alerts | US-ALT-02: Cost spike | AC-ALT-02-01: Fires on spike | TC-ALT-U-004, TC-WRK-ALT-005 |
| Alerts | US-ALT-03: Daily summary | AC-ALT-03-01: Informational daily event | TC-ALT-U-006, TC-WRK-ALT-006 |
| Alerts | US-ALT-04: Error rate | AC-ALT-04-01: Fires above threshold | TC-ALT-U-007 |
| Alerts | US-ALT-05: Model budget | AC-ALT-05-01: Fires for specific model | TC-ALT-U-008, TC-WRK-ALT-004 |
| Recommendations | US-REC-01: Detection | AC-REC-01-01 through -08: All 5 detection types | TC-REC-U-001 through TC-REC-U-008 |
| Recommendations | US-REC-02: Lifecycle | AC-REC-02-01: Generate from endpoint | TC-REC-I-005, Journey B:B2 |
| Recommendations | US-REC-02 | AC-REC-02-02: Implement changes status | TC-REC-I-007, Journey B:B5 |
| Recommendations | US-REC-02 | AC-REC-02-03: Dismiss with reason | TC-REC-I-008, Journey B:B8 |
| Recommendations | US-REC-02 | AC-REC-02-04: Update actual savings | TC-REC-I-009, Journey B:B6 |
| Recommendations | US-REC-03: Automated detection | AC-REC-03-01: Daily task runs for all workspaces | TC-WRK-REC-001, TC-WRK-REC-003 |
| Dashboard | US-DASH-01: KPIs | AC-DASH-01-01: Returns request count, cost | TC-DASH-I-001 |
| Dashboard | US-DASH-01 | AC-DASH-01-02: Caching works | TC-DASH-I-002 |
| Dashboard | US-DASH-02: Savings | AC-DASH-02-01: Savings breakdown | TC-DASH-I-006, TC-DASH-I-007 |
| Logs | US-LOG-01: View logs | AC-LOG-01-01: Paginated results | TC-LOG-I-001 |
| Logs | US-LOG-01 | AC-LOG-01-02: Filter by model, date, status | TC-LOG-I-002, TC-LOG-I-003, TC-LOG-I-004 |
| Logs | US-LOG-01 | AC-LOG-01-03: Detail view | TC-LOG-I-008 |
| Logs | US-LOG-02: Export | AC-LOG-02-01: CSV export | TC-LOG-I-011 |
| Logs | US-LOG-02 | AC-LOG-02-02: JSON export | TC-LOG-I-012 |
| Privacy | US-PRIV-01: Logging control | AC-PRIV-01-01: Prompt redacted when disabled | TC-LOG-I-006, TC-SET-I-002 |
| Privacy | US-PRIV-01 | AC-PRIV-01-02: Completion redacted when disabled | TC-LOG-I-007 |
| Privacy | US-PRIV-01 | AC-PRIV-01-03: ADMIN can update setting | TC-SET-I-013 |
| Privacy | US-PRIV-01 | AC-PRIV-01-04: Disabling queues deletion task | TC-SET-I-003 |
| Privacy | US-PRIV-02: GDPR export | AC-PRIV-02-01: Export all data enqueued | TC-SET-I-010 |
| Data Retention | US-RET-01: Auto-purge | AC-RET-01-01: FREE=30 days purged | TC-WRK-RET-001 |
| Data Retention | US-RET-01 | AC-RET-01-02: PRO=90 days boundary | TC-WRK-RET-002 |
| Data Retention | US-RET-01 | AC-RET-01-03: SCALE=730 days boundary | TC-WRK-RET-003 |
| Workers | US-WRK-01: Celery scheduling | AC-WRK-01-01: All tasks registered with correct schedule | (Celery beat config inspection) |

---

*End of API Test Plan*

*Generated: 2026-03-18 | Target: 85% coverage on app/services/ + app/core/*
