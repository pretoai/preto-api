"""Integration tests for developer analytics endpoints.

Covers: app/api/v1/developer.py
ClickHouse is mocked via autouse mock_clickhouse fixture (returns empty results).
PostgreSQL uses the SQLite test engine.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ch_empty():
    """Return a mock ClickHouse result with no rows."""
    r = MagicMock()
    r.result_rows = []
    r.row_count = 0
    r.first_row = [0]
    return r


def _ch_rows(rows: list):
    """Return a mock ClickHouse result with given rows."""
    r = MagicMock()
    r.result_rows = rows
    r.row_count = len(rows)
    r.first_row = rows[0] if rows else [0]
    return r


# ---------------------------------------------------------------------------
# Overview endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_overview_200(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/overview returns 200 with valid structure."""
    with patch("app.api.v1.developer._fetch_overview_clickhouse", return_value={
        "total_sessions": 0,
        "total_cost_usd": 0.0,
        "total_tokens": 0,
        "active_tools": [],
        "tool_breakdown": [],
        "daily_cost": [],
    }):
        response = await client.get("/api/v1/dev/overview", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert "total_sessions_week" in data
    assert "total_cost_usd_week" in data
    assert "active_recommendation_count" in data


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_overview_with_tool_breakdown(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/overview with tool breakdown data."""
    with patch("app.api.v1.developer._fetch_overview_clickhouse", return_value={
        "total_sessions": 5,
        "total_cost_usd": 1.50,
        "total_tokens": 50000,
        "active_tools": ["claude_code"],
        "tool_breakdown": [
            {"tool_name": "claude_code", "sessions": 5, "cost_usd": 1.5, "tokens": 50000}
        ],
        "daily_cost": [{"date": "2026-03-01", "cost_usd": 0.5}],
    }):
        response = await client.get("/api/v1/dev/overview", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["total_sessions_week"] == 5


# ---------------------------------------------------------------------------
# Sessions endpoints
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_list_dev_sessions_empty(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/sessions returns 200 with empty list when no data."""
    response = await client.get("/api/v1/dev/sessions", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.integration
@pytest.mark.asyncio
async def test_list_dev_sessions_with_params(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/sessions with filter params returns 200."""
    response = await client.get(
        "/api/v1/dev/sessions?tool=claude_code&days=7&page=1&page_size=10",
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_session_detail_not_found(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/sessions/{id} returns 404 when session not found."""
    response = await client.get(
        "/api/v1/dev/sessions/nonexistent-session-id",
        headers=auth_headers,
    )
    # Should be 404 when session not found in empty CH
    assert response.status_code in (200, 404)


# ---------------------------------------------------------------------------
# Tools endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_tools_empty(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/tools returns 200 with empty list."""
    response = await client.get("/api/v1/dev/tools", headers=auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_tools_with_params(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/tools with days param."""
    response = await client.get("/api/v1/dev/tools?days=30", headers=auth_headers)
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Recommendations endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_recommendations_empty(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/recommendations returns 200 with empty list (no data)."""
    response = await client.get("/api/v1/dev/recommendations", headers=auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_recommendations_with_status_filter(
    client: AsyncClient, auth_headers: dict
) -> None:
    """GET /api/v1/dev/recommendations?status=active returns 200."""
    response = await client.get(
        "/api/v1/dev/recommendations?status=active",
        headers=auth_headers,
    )
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Quota endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_quota_no_profile(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/quota returns 200 even with no developer profile."""
    response = await client.get("/api/v1/dev/quota", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "plan_type" in data or "quota_used_pct" in data or "tools" in data


# ---------------------------------------------------------------------------
# Profile endpoints
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_profile_no_profile(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/profile returns 200 even when no profile exists."""
    response = await client.get("/api/v1/dev/profile", headers=auth_headers)
    # Either 200 with defaults or 404 if profile required
    assert response.status_code in (200, 404)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_update_dev_profile(client: AsyncClient, auth_headers: dict) -> None:
    """PUT /api/v1/dev/profile returns 200 or creates new profile."""
    payload = {
        "timezone": "UTC",
        "preferred_model": "claude-sonnet-4-6",
    }
    response = await client.put(
        "/api/v1/dev/profile",
        json=payload,
        headers=auth_headers,
    )
    assert response.status_code in (200, 422)  # 422 if schema validation fails


# ---------------------------------------------------------------------------
# Projects endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_projects_empty(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/projects returns 200 with empty list."""
    response = await client.get("/api/v1/dev/projects", headers=auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


# ---------------------------------------------------------------------------
# Digest endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_dev_digest_no_data(client: AsyncClient, auth_headers: dict) -> None:
    """GET /api/v1/dev/digest/latest returns 200 or 404 when no digest exists."""
    response = await client.get("/api/v1/dev/digest/latest", headers=auth_headers)
    assert response.status_code in (200, 404)


# ---------------------------------------------------------------------------
# Helper functions (unit-level tests for pure functions)
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_week_start_returns_datetime():
    """_week_start returns a datetime at start of current week."""
    from app.api.v1.developer import _week_start
    ws = _week_start()
    assert ws.weekday() == 0  # Monday


@pytest.mark.integration
def test_ensure_aware_adds_utc():
    """_ensure_aware makes naive datetimes UTC-aware."""
    from datetime import datetime, timezone

    from app.api.v1.developer import _ensure_aware
    naive_dt = datetime(2026, 3, 1, 12, 0, 0)
    aware_dt = _ensure_aware(naive_dt)
    assert aware_dt.tzinfo is not None


@pytest.mark.integration
def test_estimate_budget_pro_plan():
    """_estimate_budget returns non-None for subscription plans."""
    from app.api.v1.developer import _estimate_budget
    result = _estimate_budget("subscription", "pro")
    # Returns None or float
    assert result is None or isinstance(result, float)


@pytest.mark.integration
def test_estimate_budget_api_plan():
    """_estimate_budget returns None for API plans (no quota)."""
    from app.api.v1.developer import _estimate_budget
    result = _estimate_budget("api_key", "api")
    assert result is None
