# Preto API — Implementation Plan Gap Analysis

**Analyzed Against:**
- `preto-api-requirements.md` (1,402 lines)
- `preto-api-technical-blueprint.md` (1,572 lines)
- `preto-proxy-requirements.md` (655 lines)
- `preto-proxy-technical-blueprint.md` (1,280 lines)
- `preto-docs-technical-blueprint.md` (1,141 lines)
- UI/UX specification (project knowledge base)

**Date:** February 13, 2026

---

## Executive Summary

The implementation plan is **solid at 85-90% coverage** — the 8-phase structure, file organization, testing strategy, and deployment approach are well thought out. However, cross-referencing against all 5 documents and the UI/UX specs reveals **23 gaps** ranging from missing API endpoints to overlooked business rules. Most are P1-P2 additions that fit naturally into existing phases — none require a structural rethink.

**Breakdown:** 5 Critical gaps (will block launch), 10 Important gaps (will cause bugs/user complaints), 8 Minor gaps (polish/nice-to-have).

---

## CRITICAL GAPS (Will Block Launch)

### 1. Usage Explorer Endpoints — Entirely Missing

**What the plan says:** Phase 2 covers Dashboard (6 endpoints). Phase 4 covers Request Logs.

**What's missing:** The entire Usage Explorer (US-5.1 through US-5.6) — one of the 18 core screens — has no endpoints in any phase.

**Required endpoints (from requirements doc, Epic 5):**
- `GET /usage/by-model` — Trend chart + breakdown table (default tab)
- `GET /usage/by-feature` — Feature breakdown + "Untagged" bucket
- `GET /usage/by-user` — Per end-user cost breakdown
- `GET /usage/by-day` — Daily table with spike indicators (>50% above 7-day avg)
- `GET /usage/by-hour` — Hourly distribution with batching insight
- `GET /usage/export?format=csv&view=by-model` — CSV export per view (max 10K rows)

These share filters with the dashboard but return different data shapes (trend chart + breakdown table per dimension). The ClickHouse queries are different GROUP BY clauses.

**Impact:** The frontend Usage Explorer screen has 5 tabs that will have no data source.

**Fix:** Add to Phase 2 (naturally extends analytics_repo.py) or create a Phase 2.5. Estimated addition: 2-3 days.

**Files missing:**
- `/app/services/usage_service.py`
- `/app/schemas/usage.py`
- `/app/api/v1/usage.py`
- `/tests/integration/test_usage_endpoints.py`

---

### 2. Workspace Deletion — Missing Entirely

**What the plan says:** Phase 5 covers settings and workspace management but has no mention of workspace deletion.

**What the spec requires (US-9.5, AC-6):**
- "Delete Workspace" button with multi-step confirmation:
  - Step 1: Type workspace name to confirm
  - Step 2: Enter password (or re-authenticate OAuth)
  - Step 3: 72-hour grace period before permanent deletion
- During grace period: workspace deactivated (no logins, proxy returns 403)
- Owner receives email with cancellation link
- After 72 hours: all data permanently deleted (PostgreSQL + ClickHouse)
- Only Owner can trigger

**Impact:** No way to close an account — compliance issue, user trust issue.

**Fix:** Add `DELETE /workspaces/{id}` and `POST /workspaces/{id}/cancel-deletion` to Phase 5 or Phase 7 (workspace section). Add a scheduled task for grace period expiry in Phase 6.

**Additional files needed:**
- Background task: `workspace_deletion_task.py` (nightly check for expired grace periods)
- Email template: `workspace_deletion_scheduled.html` + `workspace_deletion_cancelled.html`

---

### 3. Prompt Retroactive Deletion — Missing Background Task

**What the plan says:** Phase 5 covers privacy toggle for prompt_logging_enabled.

**What the spec requires (US-9.5, AC-3):** "When switched from ON to OFF: existing prompt/completion data queued for deletion within 24 hours."

The plan only handles the toggle flip. There's no background task to actually delete existing prompt data from ClickHouse when a user turns logging off.

**Impact:** Potential data privacy violation — user expects data deleted, but it persists.

**Fix:** Add a `prompt_deletion_task.py` to Phase 6 that runs nightly and processes queued prompt deletions (ALTER TABLE ... UPDATE prompt_content = NULL, completion_content = NULL WHERE workspace_id = X AND prompt_content IS NOT NULL).

---

### 4. Notification Bell & Badge Counts — No API Support

**What the plan says:** Alert endpoints cover CRUD and history.

**What the spec requires (US-10.2):**
- Notification bell in top-right showing unread alert count
- Dropdown with 5 most recent alerts
- Badge counts on sidebar for Alerts and Recommendations

**Missing endpoints:**
- `GET /notifications/unread-count` — Returns counts for alerts and recommendations badges
- `GET /notifications/recent` — Last 5 alerts for dropdown
- `POST /notifications/{id}/acknowledge` — Mark as read

**Impact:** Frontend notification bell and sidebar badges have no data source.

**Fix:** Add to Phase 4 (alerts section). Small addition: 1 day.

---

### 5. Data Export (All Data) — Missing from Privacy Settings

**What the plan says:** CSV export for logs and usage tables.

**What the spec requires (US-9.5, AC-5):** "Export All Data" button that generates a JSON file containing all stored data for the workspace (metadata + prompts if logging ON). Emailed as download link when ready (async, may take minutes).

This is a different operation from CSV table exports — it's a full workspace data export for compliance/portability.

**Missing:**
- `POST /settings/privacy/export-all` — Triggers async export
- Background task: `data_export_task.py` — Generates JSON, uploads to S3/storage, emails download link
- Email template: `data_export_ready.html`

**Impact:** GDPR data portability requirement not met.

**Fix:** Add to Phase 5 (privacy settings) + Phase 6 (background task).

---

## IMPORTANT GAPS (Will Cause Bugs or User Complaints)

### 6. Email Verification Enforcement — Incomplete Logic

**What the plan says:** Phase 1 mentions email verification sent and 72-hour grace period.

**What's missing:** There's no middleware or dependency that checks `email_verified` status and blocks access after 72 hours. The `get_current_user()` dependency needs to:
1. Check `email_verified` boolean
2. If false AND `created_at` > 72 hours ago: raise `403 EmailVerificationRequired`
3. Return a flag so frontend can show the persistent "Verify your email" banner

**Fix:** Add verification check logic in `get_current_user()` dependency in Phase 1. Add `GET /auth/resend-verification` endpoint for re-sending verification email.

---

### 7. Account Lockout Logic — Progressive Lockout Missing

**What the plan says:** "Account lockout after 5 failed login attempts (5-minute lock)."

**What the spec requires (US-1.3, AC-2 + login screen spec):**
- 5 failed attempts → 5 minute lock
- 10 failed attempts → 30 minute lock
- 15+ failed attempts → 24 hour lock

The plan only handles the first threshold. Progressive escalation is missing.

**Fix:** Expand lockout logic in `auth_service.py` Phase 1. Redis counter with progressive TTLs.

---

### 8. "Remember Me" Functionality — Missing

**What the plan says:** Phase 1 covers login with JWT.

**What the spec requires (US-1.3, AC-4):** "Remember me" checkbox. Checked = 30-day session. Unchecked = 24-hour session.

The plan hardcodes 60-minute access token + 30-day refresh token for all sessions. There's no differentiation based on "remember me."

**Fix:** Accept `remember_me` boolean in login request. If false: set refresh token expiry to 24 hours instead of 30 days.

---

### 9. Invite Link (Shareable) — Missing

**What the plan says:** Phase 5 covers invite by email.

**What the spec requires (US-9.3, AC-7):** "Generate/regenerate shareable invite link. Configure default role for link joins. Link shown with copy button. Regenerating invalidates old link."

This is separate from email invites — it's a shareable URL like `preto.ai/invite/abc123` that anyone can use.

**Missing endpoints:**
- `POST /settings/team/invite-link` — Generate/regenerate link
- `GET /settings/team/invite-link` — Get current link + default role
- `DELETE /settings/team/invite-link` — Revoke link
- `POST /auth/join-via-link/{token}` — Accept invite link

**Fix:** Add to Phase 5 team management section. ~1 day.

---

### 10. Model-Specific Budget Alerts — Missing from Alert Engine

**What the plan says:** Phase 4 covers 4 alert types, listing "Model-specific budget alerts."

**What's missing from the actual implementation spec:** The `alert_engine.py` description details budget, spike, and daily limit evaluation logic. But model-specific alerts need their own evaluation path — they query per-model spend, not total spend. There's no `alert_model_budget_task.py` in the Phase 6 tasks list.

**Fix:** Add `alert_model_budget_task.py` to Phase 6 (every 5 min, same frequency as budget task). The query is similar but adds `WHERE model = {configured_model}`.

---

### 11. Onboarding Auto-Key Generation — Implicit but Not Explicit

**What the plan says:** Phase 7 covers onboarding endpoints.

**What the spec requires (US-2.1, AC-3):** "Auto-generate one pk_live_ key for the workspace" during signup, and show it on the onboarding connect screen.

The plan mentions key generation in Phase 5 but the signup flow in Phase 1 doesn't explicitly include auto-generating a Preto API key. Onboarding in Phase 7 would then have no key to show.

**Fix:** In Phase 1 signup flow (`auth_service.py`), add key generation as part of account creation: create user → create workspace → create default API key → return key in signup response. This means `preto_api_key` model and `key_service` basic methods need to move from Phase 5 to Phase 1 (at least the creation logic).

---

### 12. Deep Link Redirect After Login — Missing

**What the plan says:** Phase 1 login returns tokens.

**What the spec requires (US-1.3, AC-3):** "After login, redirect to /dashboard. If user came from a specific URL (deep link), redirect there instead."

This is a backend concern: the login response should include `redirect_url` if a `?redirect=` parameter was passed. The `get_current_user()` dependency should return a meaningful error with a redirect hint when the JWT is expired.

**Fix:** Accept optional `redirect` param in login endpoint. Return it in the response so frontend can navigate accordingly.

---

### 13. Insights on Usage Explorer — Missing Endpoint

**What the spec requires (US-5.5, AC-4):** "If >70% of requests fall in a 4-hour window, show a tip: 'Most of your usage is between {X}-{Y}. Consider batching non-urgent requests to spread load.'"

This isn't just UI — the backend needs to calculate whether usage is clustered and return an insights object alongside the hourly data.

**Missing:** An `insights` field in the hourly usage response, computed server-side.

**Fix:** Add insight generation logic to `usage_service.py` when building the by-hour response.

---

### 14. Workspace Context Header — Missing Middleware

**What the plan says:** `get_current_workspace()` resolves from JWT claims.

**What the blueprint specifies:** The API also supports `X-Workspace-Id` header for users with multiple workspaces. The implementation plan mentions this in `deps.py` but there's no corresponding middleware entry in the middleware section.

**Fix:** Ensure `get_current_workspace()` checks both JWT `workspace_id` claim AND `X-Workspace-Id` header (header takes precedence for workspace switching).

---

### 15. Slack Webhook Delivery — Plan Tier Enforcement Missing

**What the plan says:** Alert channels include Slack webhook and generic webhook.

**What the spec requires:** Slack webhook is Pro+ only. Generic webhook is Business only.

The alert creation endpoint needs plan-tier validation: if workspace is on Free plan and user tries to add a Slack channel, return `402 PlanLimitReached`.

**Fix:** Add plan-tier check in `alert_service.py` when validating notification channels.

---

## MINOR GAPS (Polish / Nice-to-Have)

### 16. WebSocket or SSE for Onboarding Verification

**What the plan says:** Phase 7 onboarding verify endpoint uses polling (GET every 3s).

**What the spec also suggests:** "WebSocket alternative: connect to ws://api.preto.ai/onboarding/events. Server pushes 'request_received' event instantly. Falls back to polling if WebSocket fails."

Polling works fine for MVP. WebSocket is better UX but can be deferred.

**Fix:** Defer to post-MVP. Polling every 3 seconds is acceptable.

---

### 17. OpenAPI Spec File — Not Mentioned

The plan creates endpoints but doesn't mention generating or maintaining an `openapi.yaml` file. The docs blueprint (`preto-docs`) expects `static/files/openapi.yaml` to auto-generate API reference pages.

**Fix:** Add FastAPI's auto-generated OpenAPI JSON (`/api/v1/openapi.json`) to Phase 8 documentation section. Export and commit to `preto-docs` as part of release process.

---

### 18. CORS Middleware — Not Listed

The plan lists auth, rate_limit, request_id, and error_handler middleware. CORS is missing.

**What the blueprint specifies:** CORS restricted to `*.preto.ai` origins.

**Fix:** Add CORS middleware configuration in Phase 0 (FastAPI's `CORSMiddleware` with `allowed_origins`).

---

### 19. Request Logging Middleware — Mentioned in Phase 8 but Needed Earlier

Structured access logging (method, path, status, duration, user_id) is listed under Phase 8 (observability). But during development (Phases 1-7), you'll want request logging for debugging.

**Fix:** Move basic request logging middleware to Phase 0. Enhance it in Phase 8 with structured JSON format and metrics.

---

### 20. Seed Data Script — Single vs Multiple

The plan has `scripts/seed_data.py` mentioned generically, plus `scripts/seed_clickhouse_data.py` and `scripts/seed_recommendation_test_data.py` as separate scripts.

**Recommendation:** Consolidate into a single `scripts/seed_data.py` with flags: `--pricing`, `--clickhouse`, `--recommendations`, `--all`. Easier to onboard contributors.

---

### 21. Error Rate Alert Type — In Spec but Missing from Plan

**What the UI spec shows:** The alert creation form includes "Error Rate" as an alert type (alert when error rate exceeds X% within evaluation window of 15min/1h/4h/24h, requires 20+ requests).

The implementation plan lists only 4 types: Budget Threshold, Spend Spike, Daily Limit, Model-Specific. Error rate is a 5th type present in the UI spec but absent from the requirements doc's Epic 8 and the implementation plan.

**Fix:** Add as P2 (post-MVP) or include in Phase 4 if time permits. The ClickHouse query is straightforward: `countIf(status_code >= 400) / count() * 100`.

---

### 22. Monthly Counter Reset — Implicit

The plan mentions plan limit counters but doesn't have an explicit task for monthly counter reset. The proxy blueprint specifies Redis keys with TTL of 35 days (auto-expire), which handles this.

**Verify:** Ensure the `planlimits` implementation in the API (for displaying "X/10,000 requests used") reads the same Redis key that the proxy writes. No extra task needed, but the API must know the Redis key pattern.

---

### 23. preto-proxy Implementation Plan — Not Created

This gap analysis covers `preto-api` only. There is no equivalent implementation plan document for `preto-proxy`. The proxy has comprehensive requirements and blueprint documents, but no phased implementation plan with week-by-week tasks, file lists, and done criteria.

**Fix:** Create a similar 4-6 phase implementation plan for `preto-proxy` (simpler scope — fewer endpoints, no CRUD, no background jobs).

---

## Timeline Impact Assessment

| Gap | Effort to Fix | Best Phase to Add |
|---|---|---|
| 1. Usage Explorer endpoints | 2-3 days | Phase 2 (extend analytics) |
| 2. Workspace deletion | 2 days | Phase 5 + Phase 6 (task) |
| 3. Prompt retroactive deletion | 1 day | Phase 6 (new task) |
| 4. Notification bell & badges | 1 day | Phase 4 |
| 5. Data export (all data) | 2 days | Phase 5 + Phase 6 |
| 6. Email verification enforcement | 0.5 days | Phase 1 |
| 7. Progressive lockout | 0.5 days | Phase 1 |
| 8. Remember me | 0.5 days | Phase 1 |
| 9. Invite link (shareable) | 1 day | Phase 5 |
| 10. Model budget alert task | 0.5 days | Phase 6 |
| 11. Onboarding auto-key generation | 1 day | Move to Phase 1 |
| 12. Deep link redirect | 0.5 days | Phase 1 |
| 13. Usage insights | 0.5 days | Phase 2 |
| 14. Workspace context header | 0.5 days | Phase 1 |
| 15. Plan tier enforcement on alerts | 0.5 days | Phase 4 |
| 16. WebSocket onboarding | Defer | Post-MVP |
| 17. OpenAPI spec file | 0.5 days | Phase 8 |
| 18. CORS middleware | 0.5 days | Phase 0 |
| 19. Request logging earlier | 0.5 days | Phase 0 |
| 20. Consolidate seed scripts | 0.5 days | Phase 0 |
| 21. Error rate alert type | 1 day | Phase 4 or Post-MVP |
| 22. Monthly counter verification | 0.5 days | Phase 2 |
| 23. Proxy implementation plan | 3-5 days | Separate document |

**Total additional effort for gaps 1-22:** ~15-17 days

**Revised timeline:** 14-18 weeks (up from 12-16 weeks), or keep 12-16 weeks by parallelizing some items and deferring gaps 16, 21 to post-MVP.

---

## What the Plan Gets RIGHT

To be fair, here's what's well done — these are genuinely strong:

1. **Phase ordering** — Foundation → Auth → Analytics → Recommendations → Logs/Alerts → Settings → Jobs → Deploy. This is the correct dependency chain.
2. **Testing strategy** — Per-phase "Definition of Done" with specific curl commands and test counts. Very actionable.
3. **Critical files identification** — The "Top 10 Most Critical Files" list is accurate and correctly prioritized.
4. **Risk mitigation** — ClickHouse query correctness, savings accuracy, alert deduplication, Celery reliability — all real risks, all addressed.
5. **Docker Compose local dev** — Including Mailpit for email testing is a great touch.
6. **Security considerations** — bcrypt cost factor 12, AES-256, JWT expiry, webhook signature verification — all correct.
7. **Background job design** — Idempotent, timeout, retry, dead letter — exactly right for Celery.
8. **Phased delivery** — Each phase produces working, testable output. No "build everything then test."

---

## Recommended Priority Action

**Before starting Phase 0:**
1. Add CORS middleware and basic request logging to Phase 0 scope
2. Move API key model + basic creation to Phase 1 (needed for onboarding)
3. Add Usage Explorer endpoints to Phase 2
4. Add notification endpoints to Phase 4
5. Add workspace deletion + prompt deletion + data export tasks to Phase 5-6
6. Create the preto-proxy implementation plan (separate effort)

These 6 adjustments turn the plan from 90% to ~98% coverage.
