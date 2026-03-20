"""Integration tests for routing fields in request log endpoints.

Verifies that routing fields (model_requested, model_routed, routing_applied,
routing_reason, routing_confidence) are returned by the logs API endpoints.
"""

from unittest.mock import patch

import pytest
from httpx import AsyncClient


# ---------------------------------------------------------------------------
# Shared mock data
# ---------------------------------------------------------------------------

MOCK_LOG_WITH_ROUTING = {
    "request_id": "req_routed_001",
    "timestamp": "2026-03-20T10:00:00Z",
    "model": "gpt-4",
    "feature": "chat",
    "end_user_id": "user_1",
    "prompt": "Explain routing.",
    "completion": "Routing redirects requests to cheaper models.",
    "prompt_tokens": 15,
    "completion_tokens": 12,
    "total_tokens": 27,
    "total_cost_cents": 8,
    "status_code": 200,
    "latency_ms": 200,
    "metadata": None,
    "model_requested": "gpt-4",
    "model_routed": "gpt-4o-mini",
    "routing_applied": True,
    "routing_reason": "rule:simple_task",
    "routing_confidence": 0.87,
}

MOCK_LOG_WITHOUT_ROUTING = {
    "request_id": "req_normal_002",
    "timestamp": "2026-03-20T11:00:00Z",
    "model": "gpt-4",
    "feature": "chat",
    "end_user_id": "user_2",
    "prompt": "What is AI?",
    "completion": "AI is artificial intelligence.",
    "prompt_tokens": 10,
    "completion_tokens": 8,
    "total_tokens": 18,
    "total_cost_cents": 54,
    "status_code": 200,
    "latency_ms": 350,
    "metadata": None,
    "model_requested": None,
    "model_routed": None,
    "routing_applied": False,
    "routing_reason": None,
    "routing_confidence": None,
}

MOCK_DETAIL_WITH_ROUTING = {
    **MOCK_LOG_WITH_ROUTING,
    "provider": "openai",
    "provider_request_id": "chatcmpl-abc123",
}


@pytest.mark.asyncio
class TestLogsRoutingFields:
    """Tests for routing fields in log list and detail endpoints."""

    async def test_get_logs_returns_routing_fields_when_routed(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /logs should include routing fields for routed requests."""
        with patch("app.services.log_service.LogService.get_request_logs") as mock_get:
            mock_get.return_value = ([MOCK_LOG_WITH_ROUTING], 1)

            response = await client.get(
                "/api/v1/logs?start_date=2026-03-01T00:00:00Z&end_date=2026-03-31T23:59:59Z",
                headers=auth_headers,
            )

        assert response.status_code == 200
        log = response.json()["logs"][0]
        assert log["model_requested"] == "gpt-4"
        assert log["model_routed"] == "gpt-4o-mini"
        assert log["routing_applied"] is True
        assert log["routing_reason"] == "rule:simple_task"
        assert log["routing_confidence"] == pytest.approx(0.87)

    async def test_get_logs_returns_null_routing_when_not_routed(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /logs should return null/false routing fields for non-routed requests."""
        with patch("app.services.log_service.LogService.get_request_logs") as mock_get:
            mock_get.return_value = ([MOCK_LOG_WITHOUT_ROUTING], 1)

            response = await client.get(
                "/api/v1/logs?start_date=2026-03-01T00:00:00Z&end_date=2026-03-31T23:59:59Z",
                headers=auth_headers,
            )

        assert response.status_code == 200
        log = response.json()["logs"][0]
        assert log["model_requested"] is None
        assert log["model_routed"] is None
        assert log["routing_applied"] is False
        assert log["routing_reason"] is None
        assert log["routing_confidence"] is None

    async def test_get_logs_mixed_routed_and_unrouted(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /logs should correctly return both routed and non-routed in same response."""
        with patch("app.services.log_service.LogService.get_request_logs") as mock_get:
            mock_get.return_value = (
                [MOCK_LOG_WITH_ROUTING, MOCK_LOG_WITHOUT_ROUTING],
                2,
            )

            response = await client.get(
                "/api/v1/logs?start_date=2026-03-01T00:00:00Z&end_date=2026-03-31T23:59:59Z",
                headers=auth_headers,
            )

        assert response.status_code == 200
        logs = response.json()["logs"]
        assert len(logs) == 2
        assert logs[0]["routing_applied"] is True
        assert logs[0]["model_routed"] == "gpt-4o-mini"
        assert logs[1]["routing_applied"] is False
        assert logs[1]["model_routed"] is None

    async def test_get_log_detail_returns_routing_fields(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /logs/{id} should include routing fields for a routed request."""
        with patch(
            "app.services.log_service.LogService.get_request_log_detail"
        ) as mock_get:
            mock_get.return_value = MOCK_DETAIL_WITH_ROUTING

            response = await client.get(
                "/api/v1/logs/req_routed_001",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["model_requested"] == "gpt-4"
        assert data["model_routed"] == "gpt-4o-mini"
        assert data["routing_applied"] is True
        assert data["routing_reason"] == "rule:simple_task"
        assert data["routing_confidence"] == pytest.approx(0.87)
        assert data["provider"] == "openai"

    async def test_get_log_detail_routing_fields_schema(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """GET /logs/{id} response should contain all routing schema fields."""
        with patch(
            "app.services.log_service.LogService.get_request_log_detail"
        ) as mock_get:
            mock_get.return_value = MOCK_DETAIL_WITH_ROUTING

            response = await client.get(
                "/api/v1/logs/req_routed_001",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        for field in (
            "model_requested",
            "model_routed",
            "routing_applied",
            "routing_reason",
            "routing_confidence",
        ):
            assert field in data, f"Missing routing field: {field}"
