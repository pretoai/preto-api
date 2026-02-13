# Preto API — Requirements Document

**Product:** Preto.ai
**Repository:** `preto-api`
**Version:** 1.0 (Phase 1 — MVP)
**Last Updated:** February 13, 2026
**Author:** Preto Engineering

---

## Table of Contents

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [Functional Requirements](#3-functional-requirements)
   - 3.1 Authentication & Account Management
   - 3.2 Onboarding
   - 3.3 Dashboard
   - 3.4 Usage Explorer
   - 3.5 Recommendations Engine
   - 3.6 Request Logs
   - 3.7 Alerts
   - 3.8 Settings & Workspace Management
4. [Non-Functional Requirements](#4-non-functional-requirements)
5. [API Contract — Endpoint Specification](#5-api-contract--endpoint-specification)
6. [Data Models & Database Schema](#6-data-models--database-schema)
7. [Business Rules](#7-business-rules)
8. [Background Jobs & Scheduled Tasks](#8-background-jobs--scheduled-tasks)
9. [Future Scope](#9-future-scope)

---

## 1. Overview

### 1.1 Purpose

The `preto-api` service is the backend API that powers the Preto.ai web application (`preto-web`). It serves all dashboard data, analytics, recommendations, alerts, user management, billing, and settings. It reads telemetry data written by `preto-proxy` into ClickHouse and manages application state in PostgreSQL.

### 1.2 Relationship to Other Services

```
┌─────────────┐       ┌─────────────┐       ┌─────────────┐
│  preto-web  │──────►│  preto-api  │──────►│  ClickHouse │  (reads telemetry)
│  (frontend) │  REST │  (backend)  │       └─────────────┘
└─────────────┘       │             │──────►┌─────────────┐
                      │             │       │  PostgreSQL │  (reads/writes app state)
                      │             │──────►└─────────────┘
                      │             │──────►┌─────────────┐
                      └─────────────┘       │  Redis      │  (cache, sessions, jobs)
                                            └─────────────┘
```

| Service | preto-api's role |
|---|---|
| `preto-web` | Serves REST API consumed by the React frontend |
| `preto-proxy` | Reads telemetry data proxy writes to ClickHouse; manages API keys proxy validates |
| `preto-docs` | No direct interaction (static documentation site) |

### 1.3 Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.11+ |
| Framework | FastAPI |
| ORM | SQLAlchemy 2.0 (async) |
| Relational DB | PostgreSQL 15+ |
| Analytics DB | ClickHouse (read-only from API perspective) |
| Cache / Queue | Redis 7+ |
| Task Runner | Celery or ARQ (async Redis queue) |
| Auth | JWT (access + refresh tokens) + OAuth 2.0 (Google, GitHub) |
| Email | SendGrid or AWS SES |
| Deployment | Docker container, Kubernetes-ready |

### 1.4 Scope — Phase 1

| In Scope | Out of Scope |
|---|---|
| Auth (email + OAuth) | SSO / SAML (Business tier) |
| Workspace & team management | Multi-workspace billing |
| Dashboard analytics | ML-powered recommendations |
| Usage Explorer (5 views) | Anthropic/Google provider support |
| Rule-based recommendations (5 rules) | Webhooks (Business tier) |
| Request logs with detail view | Custom dashboards |
| Budget & spike alerts | Anomaly detection ML |
| Settings & API key management | Self-hosted deployment API |
| CSV export | PDF report generation |

---

## 2. Architecture

### 2.1 Application Layers

```
┌────────────────────────────────────────────────────┐
│                    API Layer                         │
│  (FastAPI routers, request validation, auth middleware) │
├────────────────────────────────────────────────────┤
│                  Service Layer                       │
│  (Business logic, orchestration, recommendation engine)│
├────────────────────────────────────────────────────┤
│                Repository Layer                      │
│  (PostgreSQL via SQLAlchemy, ClickHouse queries)     │
├────────────────────────────────────────────────────┤
│                Infrastructure                        │
│  (Database connections, Redis, email, background jobs)│
└────────────────────────────────────────────────────┘
```

### 2.2 Key Design Decisions

- **Read-heavy architecture:** Most API calls read from ClickHouse (analytics) or PostgreSQL (app state). Very few write paths.
- **ClickHouse for analytics:** All telemetry queries (dashboard, usage explorer, logs) read from ClickHouse for sub-second performance at scale.
- **PostgreSQL for app state:** Users, workspaces, teams, API keys, recommendations state, alerts config, billing — all in PostgreSQL.
- **Redis for caching:** Cache expensive ClickHouse aggregations (dashboard KPIs with 60s TTL), sessions, and rate limiting counters.
- **Background jobs:** Recommendation generation, alert checking, retention enforcement, weekly email reports run as scheduled tasks.

---

## 3. Functional Requirements

### 3.1 Authentication & Account Management (Epic 1)

#### FR-3.1.1: Sign Up with Email (US-1.1)

**Endpoint:** `POST /api/v1/auth/signup`

| Field | Validation |
|---|---|
| `name` | Required, 2-100 chars |
| `email` | Required, valid email format |
| `password` | Required, min 8 chars, 1 uppercase, 1 number |
| `company_name` | Optional |

**On success:**
1. Create user account
2. Create default workspace named `"{Name}'s Workspace"`
3. Assign `Owner` role to user in workspace
4. Generate Preto API key (`pk_live_...`) for the workspace
5. Send verification email (24-hour expiry link)
6. Return JWT access token + refresh token
7. User starts on Free tier (BR-01)

**Duplicate email:** Return `409` with `"This email is already registered."` (Do not reveal whether account exists via different error messages.)

**Email verification:**
- User can use the product before verifying
- After 72 hours unverified → restrict access until verified (return `403` on API calls with `"email_verification_required"`)

#### FR-3.1.2: Sign Up with OAuth (US-1.2)

**Endpoints:**
- `GET /api/v1/auth/oauth/google` → Redirect to Google OAuth
- `GET /api/v1/auth/oauth/github` → Redirect to GitHub OAuth
- `GET /api/v1/auth/oauth/callback` → Handle OAuth callback

**On success:** Same account creation flow as email signup. Email auto-verified for OAuth. Extract name and email from OAuth profile.

#### FR-3.1.3: Log In (US-1.3)

**Endpoint:** `POST /api/v1/auth/login`

| Field | Validation |
|---|---|
| `email` | Required |
| `password` | Required |

**Returns:** JWT access token (1 hour expiry) + refresh token (30 days expiry).

**Sessions:** Expire after 30 days of inactivity. Concurrent sessions allowed (BR-13).

#### FR-3.1.4: Token Refresh

**Endpoint:** `POST /api/v1/auth/refresh`

| Field | Validation |
|---|---|
| `refresh_token` | Required, valid JWT |

**Returns:** New access token + new refresh token. Old refresh token invalidated.

#### FR-3.1.5: Forgot Password (US-1.4)

**Endpoint:** `POST /api/v1/auth/forgot-password`

- Send password reset email with 1-hour expiry link.
- Always return `200` regardless of whether email exists (prevent enumeration).

#### FR-3.1.6: Reset Password (US-1.5)

**Endpoint:** `POST /api/v1/auth/reset-password`

| Field | Validation |
|---|---|
| `token` | Required, valid reset token |
| `new_password` | Required, same rules as signup |

#### FR-3.1.7: Logout

**Endpoint:** `POST /api/v1/auth/logout`

Invalidate current refresh token. Access token remains valid until expiry (1 hour).

---

### 3.2 Onboarding (Epic 2)

#### FR-3.2.1: Get Onboarding Status

**Endpoint:** `GET /api/v1/onboarding/status`

**Returns:**
```json
{
  "completed": false,
  "current_step": 1,
  "steps": {
    "connect": { "completed": false },
    "verify": { "completed": false, "first_request_received": false },
    "tag": { "completed": false }
  },
  "proxy_url": "https://proxy.preto.ai/v1/openai",
  "api_key": "pk_live_a3f8c91b2d4e7f0123456789abcdef01"
}
```

#### FR-3.2.2: Check First Request Received (US-2.2)

**Endpoint:** `GET /api/v1/onboarding/verify`

Polls ClickHouse for any request from this workspace. Returns:

```json
{
  "request_received": true,
  "first_request": {
    "model": "gpt-4",
    "tokens": 35,
    "cost": "$0.0021",
    "timestamp": "2026-02-13T10:30:00Z"
  }
}
```

Frontend polls this endpoint every 3 seconds during onboarding Step 2. Timeout at 5 minutes shows troubleshooting message.

#### FR-3.2.3: Complete Onboarding

**Endpoint:** `POST /api/v1/onboarding/complete`

Marks onboarding as completed. User is never shown the wizard again.

---

### 3.3 Dashboard (Epic 4)

#### FR-3.3.1: KPI Summary Cards (US-4.1)

**Endpoint:** `GET /api/v1/dashboard/kpis?from={date}&to={date}`

**Returns:**
```json
{
  "total_spend": { "value": 2847.50, "change_pct": -12.3 },
  "total_requests": { "value": 142893, "change_pct": 8.1 },
  "avg_cost_per_request": { "value": 0.0199, "change_pct": -18.7 },
  "available_savings": { "value": 1226.00, "change_pct": null }
}
```

- `change_pct`: Month-over-month comparison. `null` if insufficient data.
- `available_savings`: Sum of `potential_savings` from all active (non-dismissed, non-implemented) recommendations. Returns `null` if < 100 requests exist (BR-14).
- **Cache:** Redis with 60-second TTL.

#### FR-3.3.2: Spend Over Time (US-4.2)

**Endpoint:** `GET /api/v1/dashboard/spend-over-time?from={date}&to={date}`

**Returns:** Array of time-bucketed cost data, stacked by model.

```json
{
  "granularity": "daily",
  "series": [
    { "model": "gpt-4", "data": [{"date": "2026-02-01", "cost": 124.50}, ...] },
    { "model": "gpt-3.5-turbo", "data": [{"date": "2026-02-01", "cost": 12.30}, ...] }
  ]
}
```

**Granularity auto-scaling:** Hourly for ≤2 days, daily for ≤90 days, weekly for >90 days.

#### FR-3.3.3: Cost by Model (US-4.3)

**Endpoint:** `GET /api/v1/dashboard/cost-by-model?from={date}&to={date}`

```json
{
  "breakdown": [
    { "model": "gpt-4", "cost": 1890.00, "requests": 12893, "pct": 66.4 },
    { "model": "gpt-4o", "cost": 567.00, "requests": 5432, "pct": 19.9 },
    ...
  ]
}
```

Models sorted by cost descending. If >5 models, group remaining as `"Other"`.

#### FR-3.3.4: Cost by Feature (US-4.4)

**Endpoint:** `GET /api/v1/dashboard/cost-by-feature?from={date}&to={date}`

Same structure as cost-by-model but grouped by `feature_tag`. Requests without tag grouped as `"Untagged"`.

#### FR-3.3.5: Top Recommendations Summary (US-4.5)

**Endpoint:** `GET /api/v1/dashboard/top-recommendations`

Returns top 3 active recommendations sorted by `potential_savings` descending. If < 100 requests (BR-14), returns progress: `{"count": 47, "threshold": 100}`.

#### FR-3.3.6: Recent Activity Feed (US-4.6)

**Endpoint:** `GET /api/v1/dashboard/recent-activity`

Returns last 10 requests. Auto-refresh handled by frontend (polling every 10 seconds).

```json
{
  "requests": [
    {
      "preto_request_id": "uuid",
      "timestamp": "2026-02-13T10:30:00Z",
      "model": "gpt-4",
      "total_tokens": 350,
      "cost": 0.0234,
      "feature_tag": "chat-assistant",
      "status": "success",
      "latency_ms": 1240
    },
    ...
  ]
}
```

---

### 3.4 Usage Explorer (Epic 5)

All usage explorer endpoints share common query parameters:

| Parameter | Type | Description |
|---|---|---|
| `from` | ISO date | Start of date range |
| `to` | ISO date | End of date range |
| `model` | string[] | Filter by model(s) |
| `feature` | string[] | Filter by feature tag(s) |
| `user_id` | string[] | Filter by end user ID(s) |
| `environment` | string[] | Filter by environment(s) |
| `status` | string | `"success"` or `"error"` |
| `min_cost` | float | Minimum cost per request |
| `max_cost` | float | Maximum cost per request |

#### FR-3.4.1: Usage by Model (US-5.1)

**Endpoint:** `GET /api/v1/usage/by-model`

Returns stacked bar chart data (daily cost by model) + breakdown table.

```json
{
  "chart": {
    "granularity": "daily",
    "series": [
      { "model": "gpt-4", "data": [{"date": "...", "cost": 124.50}] }
    ]
  },
  "table": [
    {
      "model": "gpt-4",
      "requests": 12893,
      "input_tokens": 5200000,
      "output_tokens": 3200000,
      "total_tokens": 8400000,
      "cost": 1890.00,
      "pct_of_total": 66.4
    }
  ],
  "totals": { "requests": 142893, "total_tokens": 27000000, "cost": 2847.50 }
}
```

#### FR-3.4.2: Usage by Feature (US-5.2)

**Endpoint:** `GET /api/v1/usage/by-feature`

Same structure. Grouped by `feature_tag`. Untagged requests grouped as `"Untagged"`.

#### FR-3.4.3: Usage by End User (US-5.3)

**Endpoint:** `GET /api/v1/usage/by-user`

Same structure. Grouped by `end_user_id`. Top 5 users by cost flagged as `"top_spender": true`.

#### FR-3.4.4: Usage by Day (US-5.4)

**Endpoint:** `GET /api/v1/usage/by-day`

```json
{
  "days": [
    {
      "date": "2026-02-12",
      "requests": 5432,
      "tokens": 1200000,
      "cost": 98.50,
      "change_pct": 12.3,
      "is_spike": true
    }
  ]
}
```

`is_spike`: true if cost >50% above 7-day rolling average.

#### FR-3.4.5: Usage by Hour (US-5.5)

**Endpoint:** `GET /api/v1/usage/by-hour`

```json
{
  "hours": [
    { "hour": 0, "avg_requests": 120, "avg_tokens": 50000, "avg_cost": 3.20 },
    { "hour": 1, "avg_requests": 85, "avg_tokens": 35000, "avg_cost": 2.10 },
    ...
  ],
  "insight": "Most of your usage is between 9AM-1PM. Consider batching non-urgent requests to spread load."
}
```

`insight`: Generated if >70% of requests fall in a 4-hour window.

#### FR-3.4.6: Export CSV (US-5.1-5.5 common)

**Endpoint:** `GET /api/v1/usage/export?view={model|feature|user|day|hour}&format=csv`

Returns CSV file with same columns as the corresponding table view. Max 10,000 rows.

---

### 3.5 Recommendations Engine (Epic 6)

#### FR-3.5.0: Recommendation Generation

Recommendations are generated by a **scheduled background job** (runs nightly at 03:00 UTC) that analyzes the rolling 7-day window of request data per workspace. Recommendations are only generated when a workspace has ≥ 100 requests in the analysis window (BR-14).

**5 Rule-Based Detection Rules (Phase 1):**

| # | Rule | Detection Logic | Severity Thresholds |
|---|---|---|---|
| 1 | **Model Downgrade** | GPT-4 requests with `total_tokens < 500`. Min 10 flagged. | 🔴 >$500/mo, 🟡 $100-500, 🟢 <$100 |
| 2 | **Duplicate Caching** | Same `prompt_hash` appears ≥3 times in 7 days. | Same thresholds |
| 3 | **Cheaper Embeddings** | `text-embedding-3-large` with `avg_input_tokens < 500`. Min 10. | Same thresholds |
| 4 | **Prompt Optimization** | `input_tokens > 2000` AND `output_tokens < 500` AND GPT-4. Min 5 same `prompt_hash`. | Same thresholds |
| 5 | **Rate Limit Waste** | `http_status_code = 429` ≥ 10 times in 7 days. | 🔴 >50/day, 🟡 10-50, 🟢 <10 |

#### FR-3.5.1: List Recommendations (US-6.6)

**Endpoint:** `GET /api/v1/recommendations?status={active|implemented|dismissed}`

```json
{
  "total_potential_savings": 1226.00,
  "total_pct_of_spend": 43.0,
  "recommendations": [
    {
      "id": "rec_uuid",
      "type": "model_downgrade",
      "title": "Model Downgrade Opportunity",
      "description": "234 requests used GPT-4 for tasks under 500 tokens.",
      "severity": "high",
      "monthly_savings": 756.00,
      "savings_pct": 40.0,
      "effort": "easy",
      "affected_requests": 234,
      "status": "active",
      "created_at": "2026-02-12T03:00:00Z",
      "updated_at": "2026-02-12T03:00:00Z"
    }
  ]
}
```

#### FR-3.5.2: Recommendation Detail (US-6.7)

**Endpoint:** `GET /api/v1/recommendations/{id}`

Returns full detail including evidence data, implementation guide, and risk assessment. Structure varies by type:

**Model Downgrade Detail:**
```json
{
  "id": "rec_uuid",
  "type": "model_downgrade",
  "title": "Model Downgrade Opportunity",
  "severity": "high",
  "monthly_savings": 756.00,
  "current_cost": 1890.00,
  "projected_cost": 1134.00,
  "affected_requests_per_day": 234,
  "evidence": {
    "token_ranges": [
      { "range": "<100", "count": 89, "current_cost": 45.00, "savings": 38.00 },
      { "range": "100-300", "count": 102, "current_cost": 210.00, "savings": 178.00 },
      { "range": "300-500", "count": 43, "current_cost": 156.00, "savings": 120.00 }
    ]
  },
  "implementation": {
    "code_snippets": {
      "python": "...",
      "nodejs": "...",
      "curl": "...",
      "go": "..."
    }
  },
  "risk": {
    "level": "low",
    "description": "GPT-3.5 handles simple tasks well. Recommendation: A/B test with 10% traffic first."
  }
}
```

**Duplicate Caching Detail:**
```json
{
  "type": "duplicate_caching",
  "monthly_savings": 342.00,
  "unique_duplicate_prompts": 47,
  "avg_repetitions": 8.3,
  "top_duplicates": [
    { "prompt_hash": "abc123", "prompt_preview": "You are a helpful assistant that...", "repeat_count": 23, "cost_wasted": 45.00 }
  ]
}
```

#### FR-3.5.3: Mark Recommendation as Implemented (US-6.7)

**Endpoint:** `POST /api/v1/recommendations/{id}/implement`

- Records implementation timestamp.
- Moves recommendation to "Implemented" status.
- Triggers savings tracking (compare 7-day before vs after).
- Only Owner and Admin can perform this action (BR-09).

#### FR-3.5.4: Dismiss Recommendation (US-6.7)

**Endpoint:** `POST /api/v1/recommendations/{id}/dismiss`

```json
{ "reason": "not_applicable" | "already_doing" | "too_risky" }
```

#### FR-3.5.5: Snooze Recommendation (US-6.7)

**Endpoint:** `POST /api/v1/recommendations/{id}/snooze`

```json
{ "days": 7 | 14 | 30 }
```

#### FR-3.5.6: Track Implemented Savings (US-6.8)

**Endpoint:** `GET /api/v1/recommendations/{id}/tracking`

Available 3+ days after implementation:

```json
{
  "predicted_savings": 756.00,
  "actual_savings": 680.00,
  "tracking_status": "on_track",
  "days_tracked": 7,
  "before_avg_daily_cost": 108.00,
  "after_avg_daily_cost": 11.00
}
```

`tracking_status`: `"measuring"` (< 3 days), `"on_track"`, `"below_expected"`, `"exceeding_expectations"`.

---

### 3.6 Request Logs (Epic 7)

#### FR-3.6.1: List Request Logs (US-7.1)

**Endpoint:** `GET /api/v1/logs`

**Query Parameters:**

| Parameter | Type | Description |
|---|---|---|
| `page` | int | Page number (default: 1) |
| `per_page` | int | Rows per page (default: 50, max: 100) |
| `sort_by` | string | Column to sort by (default: `timestamp`) |
| `sort_order` | string | `asc` or `desc` (default: `desc`) |
| `search` | string | Text search across prompt content, request ID, user ID |
| `from`, `to` | ISO date | Date range |
| `model`, `feature`, `user_id`, `environment`, `status` | string | Filters |
| `min_cost`, `max_cost` | float | Cost range filter |

**Returns:**
```json
{
  "data": [
    {
      "preto_request_id": "uuid",
      "timestamp": "2026-02-13T10:30:00Z",
      "model": "gpt-4",
      "input_tokens": 1045,
      "output_tokens": 287,
      "cost": 0.0487,
      "feature_tag": "chat-assistant",
      "status": "success",
      "latency_ms": 1240
    }
  ],
  "pagination": {
    "page": 1,
    "per_page": 50,
    "total_rows": 142893,
    "total_pages": 2858
  }
}
```

**Performance:** Target < 2 seconds initial load. Only show data within plan's retention window (BR-01/02/03/05).

#### FR-3.6.2: Request Detail (US-7.2)

**Endpoint:** `GET /api/v1/logs/{preto_request_id}`

```json
{
  "preto_request_id": "uuid",
  "timestamp": "2026-02-13T10:30:00Z",
  "status": "success",
  "http_status_code": 200,
  "model": "gpt-4-0125-preview",
  "latency_ms": 1240,
  "cost": {
    "input_tokens": 1045,
    "input_cost": 0.03135,
    "output_tokens": 287,
    "output_cost": 0.01722,
    "total_cost": 0.04857,
    "pricing_used": { "input_per_1k": 0.03, "output_per_1k": 0.06 }
  },
  "tags": {
    "feature_tag": "chat-assistant",
    "end_user_id": "user_42",
    "environment": "production"
  },
  "prompt_content": "...",
  "completion_content": "...",
  "optimization_hint": {
    "message": "This request could cost $0.04 less using GPT-3.5-turbo.",
    "recommendation_id": "rec_uuid"
  }
}
```

- `prompt_content` and `completion_content`: Only included if workspace has prompt logging ON (BR-15). Otherwise `null` with a message.
- `optimization_hint`: Included if request matches any active recommendation rule.

#### FR-3.6.3: Export Logs (US-7.1 AC-6)

**Endpoint:** `GET /api/v1/logs/export?format=csv`

Same filters as list endpoint. Max 10,000 rows per export. Returns CSV with all columns.

---

### 3.7 Alerts (Epic 8)

#### FR-3.7.1: Create Alert Rule

**Endpoint:** `POST /api/v1/alerts`

**Alert Types:**

**Type 1: Budget Threshold (US-8.1)**
```json
{
  "name": "Monthly budget warning",
  "type": "budget_threshold",
  "config": {
    "monthly_budget": 5000.00,
    "thresholds": [50, 80, 100]
  },
  "channels": {
    "email": ["cto@company.com"],
    "slack_webhook": "https://hooks.slack.com/...",
    "webhook": "https://company.com/webhook"
  }
}
```

- Checked every **5 minutes** by background job.
- Each threshold fires **once per month**, resets on 1st of month.
- Slack webhook: Pro+ plans only. Generic webhook: Business plan only.

**Type 2: Spend Spike (US-8.2)**
```json
{
  "name": "Unusual spend alert",
  "type": "spend_spike",
  "config": {
    "threshold_pct": 50
  },
  "channels": { "email": ["cto@company.com"] }
}
```

- Compared: Current 24-hour rolling spend vs 7-day daily average.
- Checked **hourly**.
- **24-hour cooldown** after firing to avoid alert fatigue.

**Type 3: Daily Spend Limit (US-8.3)**
```json
{
  "name": "Daily limit",
  "type": "daily_limit",
  "config": {
    "daily_limit": 200.00
  },
  "channels": { "email": ["team@company.com"] }
}
```

**Type 4: Model-Specific Alert (US-8.4)**
```json
{
  "name": "GPT-4 budget",
  "type": "model_budget",
  "config": {
    "model": "gpt-4",
    "monthly_budget": 1000.00,
    "thresholds": [80, 100]
  },
  "channels": { "email": ["cto@company.com"] }
}
```

#### FR-3.7.2: List Alert Rules (US-8.5)

**Endpoint:** `GET /api/v1/alerts`

```json
{
  "alerts": [
    {
      "id": "alert_uuid",
      "name": "Monthly budget warning",
      "type": "budget_threshold",
      "enabled": true,
      "last_triggered": "2026-02-10T14:30:00Z",
      "config": { ... },
      "channels": { ... }
    }
  ]
}
```

#### FR-3.7.3: Alert History (US-8.6)

**Endpoint:** `GET /api/v1/alerts/history`

```json
{
  "events": [
    {
      "id": "event_uuid",
      "alert_id": "alert_uuid",
      "alert_name": "Monthly budget warning",
      "type": "budget_threshold",
      "triggered_at": "2026-02-10T14:30:00Z",
      "details": {
        "current_spend": 4250.00,
        "budget": 5000.00,
        "threshold_pct": 80,
        "projected_month_end": 6120.00,
        "top_model": "gpt-4"
      },
      "channels_notified": ["email"]
    }
  ]
}
```

#### FR-3.7.4: Update/Delete Alert

- `PUT /api/v1/alerts/{id}` — Update alert config
- `DELETE /api/v1/alerts/{id}` — Delete alert rule
- `POST /api/v1/alerts/{id}/toggle` — Enable/disable alert

**Permissions:** Only Owner and Admin can create/edit/delete alerts. Viewers can view list and history (BR-09).

---

### 3.8 Settings & Workspace Management (Epic 9)

#### FR-3.8.1: General Settings (US-9.1)

**Endpoint:** `GET /PUT /api/v1/settings/general`

```json
{
  "workspace_name": "Acme Inc.",
  "timezone": "America/New_York",
  "currency": "USD",
  "weekly_report": {
    "enabled": true,
    "recipients": ["cto@company.com", "finance@company.com"]
  }
}
```

- Currency: USD only in Phase 1 (read-only).
- Weekly report: Sends every Monday at 9 AM (workspace timezone).

#### FR-3.8.2: Manage Preto API Keys (US-9.2)

**Endpoints:**
- `POST /api/v1/settings/keys` — Create key
- `GET /api/v1/settings/keys` — List keys
- `DELETE /api/v1/settings/keys/{id}` — Revoke key

**Create key response** (full key shown only once):
```json
{
  "id": "key_uuid",
  "name": "Production",
  "key": "pk_live_a3f8c91b2d4e7f0123456789abcdef01",
  "created_at": "2026-02-13T10:00:00Z"
}
```

**List keys response** (masked):
```json
{
  "keys": [
    {
      "id": "key_uuid",
      "name": "Production",
      "key_masked": "pk_live_a3f...ef01",
      "status": "active",
      "created_at": "2026-02-13T10:00:00Z",
      "last_used_at": "2026-02-13T12:30:00Z"
    }
  ]
}
```

- Max 10 active keys per workspace.
- Revoked keys shown with `"status": "revoked"`.

#### FR-3.8.3: Manage Stored Provider Keys (US-3.3)

**Endpoints:**
- `POST /api/v1/settings/provider-keys` — Store OpenAI key
- `GET /api/v1/settings/provider-keys` — List stored keys (masked)
- `POST /api/v1/settings/provider-keys/{id}/test` — Test key validity
- `DELETE /api/v1/settings/provider-keys/{id}` — Delete stored key

**Store key:** Validate format (`sk-` prefix), encrypt with AES-256, store.

**Test key:** Make lightweight API call to OpenAI (`GET /v1/models`) to verify validity. Return `{"valid": true}` or `{"valid": false, "error": "..."}`.

#### FR-3.8.4: Team Management (US-9.3)

**Endpoints:**
- `GET /api/v1/settings/team` — List members + pending invites
- `POST /api/v1/settings/team/invite` — Invite by email
- `POST /api/v1/settings/team/invite-link` — Generate invite link
- `PUT /api/v1/settings/team/{user_id}/role` — Change role
- `DELETE /api/v1/settings/team/{user_id}` — Remove member
- `POST /api/v1/settings/team/transfer-ownership` — Transfer ownership

**Invite:**
```json
{
  "emails": ["dev1@company.com", "dev2@company.com"],
  "role": "viewer"
}
```

- Invite email with 7-day expiry link.
- Free tier: 1 user only → return `402` with upgrade prompt (BR-01).
- Pro tier: Max 5 users (BR-02).
- Business tier: Unlimited (BR-03).

**Roles (BR-09):**

| Permission | Owner | Admin | Viewer |
|---|---|---|---|
| View dashboard, usage, recommendations, logs | ✅ | ✅ | ✅ |
| Create/edit alerts | ✅ | ✅ | ❌ |
| Manage API keys | ✅ | ✅ | ❌ |
| Manage team | ✅ | ✅ | ❌ |
| Manage stored provider keys | ✅ | ✅ | ❌ |
| Mark recommendations implemented/dismissed | ✅ | ✅ | ❌ |
| Manage billing | ✅ | ❌ | ❌ |
| Delete workspace | ✅ | ❌ | ❌ |

#### FR-3.8.5: Privacy Settings (US-9.4)

**Endpoint:** `GET /PUT /api/v1/settings/privacy`

```json
{
  "prompt_logging_enabled": true
}
```

When toggled OFF, proxy stops storing `prompt_content` and `completion_content` for new requests. Existing stored prompts are not retroactively deleted. `prompt_hash` is always stored regardless.

#### FR-3.8.6: Billing (US-9.5)

**Endpoint:** `GET /api/v1/settings/billing`

```json
{
  "plan": "free",
  "limits": { "requests": 10000, "seats": 1, "retention_days": 7 },
  "usage": { "requests_this_month": 4523, "seats_used": 1 },
  "upgrade_url": "https://preto.ai/billing/upgrade"
}
```

#### FR-3.8.7: Workspace Switcher (US-10.4)

**Endpoint:** `GET /api/v1/workspaces`

Lists all workspaces the current user belongs to.

**Endpoint:** `POST /api/v1/workspaces` — Create new workspace.

---

## 4. Non-Functional Requirements

### 4.1 Performance

| Metric | Requirement |
|---|---|
| **Dashboard KPIs** | < 2 seconds response time |
| **Usage Explorer queries** | < 3 seconds for 90-day range |
| **Request Logs list** | < 2 seconds initial load |
| **Request Logs search** | < 3 seconds full-text search |
| **CSV export** | < 10 seconds for 10K rows |
| **API rate limit** | 60 requests/minute per user (BR-16) |

### 4.2 Reliability

| Requirement | Detail |
|---|---|
| **Availability** | 99.9% uptime |
| **Database failover** | PostgreSQL with read replicas. ClickHouse cluster mode. |
| **Background job resilience** | Failed jobs retry 3x with backoff. Dead letter queue for investigation. |
| **Graceful shutdown** | Complete in-flight requests before shutting down (30s grace period) |

### 4.3 Security

| Requirement | Detail |
|---|---|
| **Authentication** | JWT with RS256 signing. Access token: 1h expiry. Refresh token: 30 days. |
| **Authorization** | Role-based (Owner/Admin/Viewer) checked at middleware level |
| **API key encryption** | AES-256 for stored provider keys. bcrypt for Preto API key hashes. |
| **CORS** | Allow only `*.preto.ai` origins |
| **Rate limiting** | 60 req/min per user on API endpoints (BR-16) |
| **Input validation** | Pydantic models for all request bodies. SQL parameterization for all queries. |
| **Password hashing** | bcrypt with cost factor 12 |
| **Session management** | Refresh tokens stored hashed in DB. Revocable. |
| **Audit trail** | Log all admin actions (team changes, key creation/revocation, settings changes) |

### 4.4 Scalability

| Requirement | Detail |
|---|---|
| **Horizontal scaling** | Stateless API — scale by adding instances |
| **Database connection pooling** | SQLAlchemy async pool (PostgreSQL), connection pool (ClickHouse) |
| **Query optimization** | Use ClickHouse materialized views for dashboard aggregations |
| **Caching strategy** | Redis cache for dashboard KPIs (60s TTL), workspace settings (5min TTL), user sessions |
| **Pagination** | All list endpoints paginated. No unbounded queries. |

### 4.5 Observability

| Signal | Detail |
|---|---|
| **Structured logging** | JSON logs with request_id, user_id, workspace_id, endpoint, status, duration_ms |
| **Metrics** | Request latency, error rate, DB query time, cache hit ratio, background job duration |
| **Health endpoint** | `GET /api/v1/health` → checks PostgreSQL, ClickHouse, Redis connectivity |
| **Tracing** | OpenTelemetry trace context propagated across services |

---

## 5. API Contract — Endpoint Specification

### 5.1 Base URL

```
https://api.preto.ai/api/v1
```

### 5.2 Authentication Header

All endpoints (except auth) require:
```
Authorization: Bearer {jwt_access_token}
```

### 5.3 Standard Response Envelope

**Success:**
```json
{
  "data": { ... },
  "meta": { "request_id": "uuid" }
}
```

**Error:**
```json
{
  "error": {
    "code": "validation_error",
    "message": "Human-readable message",
    "details": { ... }
  },
  "meta": { "request_id": "uuid" }
}
```

### 5.4 Standard Error Codes

| HTTP Status | Code | When |
|---|---|---|
| `400` | `validation_error` | Invalid request body or params |
| `401` | `unauthorized` | Missing or expired token |
| `403` | `forbidden` | Insufficient role permissions |
| `403` | `email_verification_required` | Email not verified after 72 hours |
| `404` | `not_found` | Resource doesn't exist |
| `402` | `plan_limit_reached` | Feature requires upgrade |
| `409` | `conflict` | Duplicate resource (e.g., email already registered) |
| `429` | `rate_limited` | API rate limit exceeded |
| `500` | `internal_error` | Unexpected server error |

### 5.5 Full Endpoint Map

| Method | Endpoint | Description | Auth | Role |
|---|---|---|---|---|
| **Auth** | | | | |
| POST | `/auth/signup` | Register with email | No | — |
| POST | `/auth/login` | Login | No | — |
| POST | `/auth/refresh` | Refresh token | No | — |
| POST | `/auth/forgot-password` | Request password reset | No | — |
| POST | `/auth/reset-password` | Reset password | No | — |
| POST | `/auth/logout` | Logout | Yes | Any |
| GET | `/auth/oauth/google` | Google OAuth redirect | No | — |
| GET | `/auth/oauth/github` | GitHub OAuth redirect | No | — |
| GET | `/auth/oauth/callback` | OAuth callback | No | — |
| **Onboarding** | | | | |
| GET | `/onboarding/status` | Get onboarding status | Yes | Any |
| GET | `/onboarding/verify` | Check first request | Yes | Any |
| POST | `/onboarding/complete` | Mark complete | Yes | Any |
| **Dashboard** | | | | |
| GET | `/dashboard/kpis` | KPI summary cards | Yes | Any |
| GET | `/dashboard/spend-over-time` | Spend trend chart | Yes | Any |
| GET | `/dashboard/cost-by-model` | Model breakdown | Yes | Any |
| GET | `/dashboard/cost-by-feature` | Feature breakdown | Yes | Any |
| GET | `/dashboard/top-recommendations` | Top 3 recommendations | Yes | Any |
| GET | `/dashboard/recent-activity` | Last 10 requests | Yes | Any |
| **Usage Explorer** | | | | |
| GET | `/usage/by-model` | Usage by model | Yes | Any |
| GET | `/usage/by-feature` | Usage by feature | Yes | Any |
| GET | `/usage/by-user` | Usage by end user | Yes | Any |
| GET | `/usage/by-day` | Usage by day | Yes | Any |
| GET | `/usage/by-hour` | Usage by hour | Yes | Any |
| GET | `/usage/export` | Export CSV | Yes | Any |
| **Recommendations** | | | | |
| GET | `/recommendations` | List recommendations | Yes | Any |
| GET | `/recommendations/{id}` | Recommendation detail | Yes | Any |
| POST | `/recommendations/{id}/implement` | Mark implemented | Yes | Owner/Admin |
| POST | `/recommendations/{id}/dismiss` | Dismiss | Yes | Owner/Admin |
| POST | `/recommendations/{id}/snooze` | Snooze | Yes | Owner/Admin |
| GET | `/recommendations/{id}/tracking` | Savings tracking | Yes | Any |
| **Request Logs** | | | | |
| GET | `/logs` | List logs (paginated) | Yes | Any |
| GET | `/logs/{request_id}` | Request detail | Yes | Any |
| GET | `/logs/export` | Export CSV | Yes | Any |
| **Alerts** | | | | |
| POST | `/alerts` | Create alert rule | Yes | Owner/Admin |
| GET | `/alerts` | List alert rules | Yes | Any |
| PUT | `/alerts/{id}` | Update alert | Yes | Owner/Admin |
| DELETE | `/alerts/{id}` | Delete alert | Yes | Owner/Admin |
| POST | `/alerts/{id}/toggle` | Enable/disable | Yes | Owner/Admin |
| GET | `/alerts/history` | Alert event history | Yes | Any |
| **Settings** | | | | |
| GET/PUT | `/settings/general` | General settings | Yes | Owner/Admin (write) |
| POST | `/settings/keys` | Create Preto API key | Yes | Owner/Admin |
| GET | `/settings/keys` | List Preto API keys | Yes | Any (masked) |
| DELETE | `/settings/keys/{id}` | Revoke key | Yes | Owner/Admin |
| POST | `/settings/provider-keys` | Store provider key | Yes | Owner/Admin |
| GET | `/settings/provider-keys` | List provider keys | Yes | Any (masked) |
| POST | `/settings/provider-keys/{id}/test` | Test provider key | Yes | Owner/Admin |
| DELETE | `/settings/provider-keys/{id}` | Delete provider key | Yes | Owner/Admin |
| GET/PUT | `/settings/privacy` | Privacy settings | Yes | Owner/Admin (write) |
| GET | `/settings/billing` | Billing info | Yes | Owner |
| **Team** | | | | |
| GET | `/settings/team` | List team | Yes | Any |
| POST | `/settings/team/invite` | Invite by email | Yes | Owner/Admin |
| POST | `/settings/team/invite-link` | Generate invite link | Yes | Owner/Admin |
| PUT | `/settings/team/{user_id}/role` | Change role | Yes | Owner/Admin |
| DELETE | `/settings/team/{user_id}` | Remove member | Yes | Owner/Admin |
| POST | `/settings/team/transfer-ownership` | Transfer ownership | Yes | Owner |
| **Workspaces** | | | | |
| GET | `/workspaces` | List user's workspaces | Yes | Any |
| POST | `/workspaces` | Create workspace | Yes | Any |
| **System** | | | | |
| GET | `/health` | Health check | No | — |

---

## 6. Data Models & Database Schema

### 6.1 PostgreSQL Schema

#### 6.1.1 `users`

```sql
CREATE TABLE users (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                VARCHAR(100) NOT NULL,
    email               VARCHAR(255) UNIQUE NOT NULL,
    password_hash       VARCHAR(255),
    oauth_provider      VARCHAR(50),
    oauth_id            VARCHAR(255),
    email_verified      BOOLEAN DEFAULT false,
    email_verified_at   TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);
```

#### 6.1.2 `workspaces`

```sql
CREATE TABLE workspaces (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                    VARCHAR(100) NOT NULL,
    slug                    VARCHAR(100) UNIQUE NOT NULL,
    plan                    VARCHAR(20) DEFAULT 'free',
    timezone                VARCHAR(50) DEFAULT 'UTC',
    prompt_logging_enabled  BOOLEAN DEFAULT true,
    onboarding_completed    BOOLEAN DEFAULT false,
    weekly_report_enabled   BOOLEAN DEFAULT false,
    weekly_report_recipients TEXT[],
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    updated_at              TIMESTAMPTZ DEFAULT NOW()
);
```

#### 6.1.3 `workspace_members`

```sql
CREATE TABLE workspace_members (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role            VARCHAR(20) NOT NULL CHECK (role IN ('owner', 'admin', 'viewer')),
    joined_at       TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(workspace_id, user_id)
);
```

#### 6.1.4 `invites`

```sql
CREATE TABLE invites (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    email           VARCHAR(255) NOT NULL,
    role            VARCHAR(20) NOT NULL DEFAULT 'viewer',
    token           VARCHAR(255) UNIQUE NOT NULL,
    status          VARCHAR(20) DEFAULT 'pending',
    invited_by      UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    expires_at      TIMESTAMPTZ NOT NULL,
    accepted_at     TIMESTAMPTZ
);
```

#### 6.1.5 `preto_api_keys`

```sql
CREATE TABLE preto_api_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    key_hash        VARCHAR(255) NOT NULL,
    key_prefix      VARCHAR(20) NOT NULL,
    key_suffix      VARCHAR(10) NOT NULL,
    name            VARCHAR(100) NOT NULL,
    status          VARCHAR(20) DEFAULT 'active',
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    last_used_at    TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ
);
CREATE INDEX idx_api_keys_workspace ON preto_api_keys(workspace_id, status);
```

#### 6.1.6 `stored_provider_keys`

```sql
CREATE TABLE stored_provider_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    provider        VARCHAR(50) NOT NULL,
    encrypted_key   BYTEA NOT NULL,
    key_prefix      VARCHAR(20) NOT NULL,
    key_suffix      VARCHAR(10) NOT NULL,
    is_valid        BOOLEAN DEFAULT true,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(workspace_id, provider)
);
```

#### 6.1.7 `recommendations`

```sql
CREATE TABLE recommendations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id        UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    type                VARCHAR(50) NOT NULL,
    title               VARCHAR(200) NOT NULL,
    description         TEXT,
    severity            VARCHAR(20) NOT NULL,
    monthly_savings     FLOAT NOT NULL,
    savings_pct         FLOAT,
    effort              VARCHAR(20),
    affected_requests   INT,
    evidence            JSONB,
    status              VARCHAR(20) DEFAULT 'active',
    dismiss_reason      VARCHAR(50),
    implemented_at      TIMESTAMPTZ,
    snoozed_until       TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_recs_workspace ON recommendations(workspace_id, status);
```

#### 6.1.8 `alert_rules`

```sql
CREATE TABLE alert_rules (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name            VARCHAR(200) NOT NULL,
    type            VARCHAR(50) NOT NULL,
    config          JSONB NOT NULL,
    channels        JSONB NOT NULL,
    enabled         BOOLEAN DEFAULT true,
    created_by      UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);
```

#### 6.1.9 `alert_events`

```sql
CREATE TABLE alert_events (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    alert_rule_id   UUID NOT NULL REFERENCES alert_rules(id) ON DELETE CASCADE,
    workspace_id    UUID NOT NULL REFERENCES workspaces(id),
    triggered_at    TIMESTAMPTZ DEFAULT NOW(),
    details         JSONB NOT NULL,
    channels_notified TEXT[]
);
CREATE INDEX idx_alert_events_ws ON alert_events(workspace_id, triggered_at DESC);
```

#### 6.1.10 `refresh_tokens`

```sql
CREATE TABLE refresh_tokens (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash      VARCHAR(255) NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    revoked_at      TIMESTAMPTZ
);
```

#### 6.1.11 `model_pricing`

```sql
CREATE TABLE model_pricing (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider            VARCHAR(50) NOT NULL,
    model               VARCHAR(100) NOT NULL,
    input_per_1k        FLOAT NOT NULL,
    output_per_1k       FLOAT,
    effective_from       DATE NOT NULL,
    effective_until      DATE,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(provider, model, effective_from)
);
```

### 6.2 ClickHouse Schema

The ClickHouse tables (`llm_requests`, `llm_metrics_hourly`) are defined in the preto-proxy requirements. The `preto-api` reads from these tables but does not write to them.

### 6.3 Redis Keys

| Key Pattern | Purpose | TTL |
|---|---|---|
| `session:{user_id}:{token_hash}` | Active session tracking | 30 days |
| `cache:dashboard:kpis:{workspace_id}:{date_range_hash}` | Dashboard KPI cache | 60 seconds |
| `cache:recs:{workspace_id}` | Recommendations cache | 5 minutes |
| `rate_limit:api:{user_id}` | API rate limiter (60/min) | Rolling 1 minute |
| `onboarding:poll:{workspace_id}` | Onboarding verification polling | 10 minutes |
| `alert:cooldown:{alert_id}` | Alert cooldown tracking | 24 hours |
| `alert:threshold:{alert_id}:{month}:{pct}` | Budget threshold fired tracking | 35 days |

---

## 7. Business Rules

Complete business rules referenced across the application:

| ID | Rule | Detail | Affected Areas |
|---|---|---|---|
| **BR-01** | Free tier limits | 10K requests/month, 1 user, 7-day retention. Resets 1st of month UTC. | Proxy logging, team invites, data queries |
| **BR-02** | Pro tier limits | 250K requests/month, 5 users, 90-day retention. $49/month. | Same |
| **BR-03** | Business tier limits | 2M requests/month, unlimited users, 1-year retention, SSO, webhooks. $199/month. | Same + SSO, webhooks |
| **BR-04** | Overage behavior | Proxy forwards but stops logging. Dashboard banner shown. | Proxy, dashboard banners |
| **BR-05** | Retention enforcement | Soft-delete nightly at 02:00 UTC. Purge after 7 more days. | Background job, queries |
| **BR-06** | Cost calculation | OpenAI published pricing at time of request. | Proxy, pricing table |
| **BR-07** | Currency | USD only in Phase 1. | All monetary displays |
| **BR-08** | Timezone | Stored UTC. Displayed in workspace timezone. | All timestamp displays |
| **BR-09** | Role permissions | Owner > Admin > Viewer. See permission matrix. | All write endpoints |
| **BR-10** | Proxy latency SLA | < 100ms p99. | Proxy (monitored by API) |
| **BR-11** | Proxy transparency | Never modify request/response body. | Proxy |
| **BR-12** | API key security | AES-256 encryption at rest. Masked in UI. | Key management |
| **BR-13** | Session management | 30-day inactivity expiry. Concurrent sessions allowed. | Auth |
| **BR-14** | Recommendation threshold | ≥ 100 requests in 7-day rolling window. | Recommendations |
| **BR-15** | Prompt logging default | ON for new workspaces. Configurable. | Proxy, settings |
| **BR-16** | Rate limiting | API: 60 req/min per user. Proxy: 1000 req/s per workspace. | Middleware |
| **BR-17** | Data freshness | Dashboard data within 60 seconds of proxy receipt. | ClickHouse queries |
| **BR-18** | Request ID | UUID v4 per proxied request, returned in header. | Proxy, logs |

---

## 8. Background Jobs & Scheduled Tasks

| Job | Schedule | Description |
|---|---|---|
| **Recommendation generation** | Daily at 03:00 UTC | Analyze 7-day rolling window per workspace. Run 5 detection rules. Create/update recommendation records. |
| **Budget alert check** | Every 5 minutes | Check cumulative monthly spend against each budget threshold alert. |
| **Spend spike check** | Every hour | Compare 24-hour rolling spend against 7-day daily average for each spike alert. |
| **Daily limit check** | Every hour | Check current day's spend against daily limit alerts. |
| **Model budget check** | Every 5 minutes | Check model-specific budget thresholds. |
| **Retention enforcement** | Daily at 02:00 UTC | Soft-delete ClickHouse data older than plan's retention window. |
| **Retention purge** | Daily at 02:30 UTC | Hard-delete soft-deleted data older than 7 days. |
| **Weekly email report** | Monday 09:00 (workspace TZ) | Send weekly spend summary to configured recipients. |
| **Savings tracking** | Daily at 04:00 UTC | For implemented recommendations, compare before/after spend. Update tracking status. |
| **Monthly counter reset** | 1st of month, 00:01 UTC | Reset request counters (handled via Redis key TTL). |
| **Invite expiry cleanup** | Daily at 01:00 UTC | Mark expired invites (>7 days) as expired. |

---

## 9. Future Scope

| Feature | Phase | Description |
|---|---|---|
| **Anthropic support** | 1B | New provider in pricing table, proxy routes, dashboard filters |
| **ML-powered recommendations** | 2 | Replace/augment rule-based engine with ML models (clustering, forecasting) |
| **Cost forecasting** | 2 | Time-series prediction of monthly spend |
| **Custom dashboards** | 2 | User-configurable dashboard widgets |
| **Webhooks** | 2 (Business) | Webhook notifications for alerts and events |
| **SSO / SAML** | 2 (Business) | Enterprise SSO integration |
| **Audit log API** | 2 | Expose admin action audit trail via API |
| **Public API** | 2 | Allow customers to query their own data programmatically |
| **Multi-currency** | 3 | Support EUR, GBP, etc. |
| **Self-hosted API** | 3 | Configurable backend for self-hosted deployments |

---

*End of preto-api requirements.*
