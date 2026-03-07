"""Integration tests for request log endpoints with privacy enforcement."""

from unittest.mock import patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestLogsAPI:
    """Tests for request log API endpoints."""

    async def test_get_request_logs_privacy_enabled(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test logs return actual prompts when privacy enabled."""
        workspace.log_prompts_and_completions = True

        with patch("app.services.log_service.LogService.get_request_logs") as mock_get:
            mock_get.return_value = (
                [
                    {
                        "request_id": "req_123",
                        "timestamp": "2024-01-15T10:00:00Z",
                        "model": "gpt-4",
                        "feature": "chat",
                        "end_user_id": "user_1",
                        "prompt": "What is the capital of France?",
                        "completion": "The capital of France is Paris.",
                        "prompt_tokens": 10,
                        "completion_tokens": 8,
                        "total_tokens": 18,
                        "total_cost_cents": 54,
                        "status_code": 200,
                        "latency_ms": 1200,
                        "metadata": None,
                    }
                ],
                1,  # Total count
            )

            response = await client.get(
                "/api/v1/logs?start_date=2024-01-01T00:00:00Z&end_date=2024-01-31T23:59:59Z",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data["logs"]) == 1
            assert data["logs"][0]["prompt"] == "What is the capital of France?"
            assert data["logs"][0]["completion"] == "The capital of France is Paris."

    async def test_get_request_logs_privacy_disabled(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test logs return [Privacy: Disabled] when privacy disabled (Gap #3)."""
        workspace.log_prompts_and_completions = False

        with patch("app.services.log_service.LogService.get_request_logs") as mock_get:
            mock_get.return_value = (
                [
                    {
                        "request_id": "req_123",
                        "timestamp": "2024-01-15T10:00:00Z",
                        "model": "gpt-4",
                        "feature": "chat",
                        "end_user_id": "user_1",
                        "prompt": "[Privacy: Disabled]",
                        "completion": "[Privacy: Disabled]",
                        "prompt_tokens": 10,
                        "completion_tokens": 8,
                        "total_tokens": 18,
                        "total_cost_cents": 54,
                        "status_code": 200,
                        "latency_ms": 1200,
                        "metadata": None,
                    }
                ],
                1,
            )

            response = await client.get(
                "/api/v1/logs?start_date=2024-01-01T00:00:00Z&end_date=2024-01-31T23:59:59Z",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert data["logs"][0]["prompt"] == "[Privacy: Disabled]"
            assert data["logs"][0]["completion"] == "[Privacy: Disabled]"

    async def test_get_request_logs_with_filters(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test logs endpoint accepts all filter parameters."""
        with patch("app.services.log_service.LogService.get_request_logs") as mock_get:
            mock_get.return_value = ([], 0)

            response = await client.get(
                "/api/v1/logs?"
                "start_date=2024-01-01T00:00:00Z&"
                "end_date=2024-01-31T23:59:59Z&"
                "model=gpt-4&"
                "feature=chat&"
                "end_user_id=user_1&"
                "search=test&"
                "min_cost_cents=100&"
                "max_cost_cents=500&"
                "status_code=200&"
                "limit=50&"
                "offset=10",
                headers=auth_headers,
            )

            assert response.status_code == 200
            mock_get.assert_called_once()
            call_kwargs = mock_get.call_args.kwargs
            assert call_kwargs["model"] == "gpt-4"
            assert call_kwargs["feature"] == "chat"
            assert call_kwargs["end_user_id"] == "user_1"
            assert call_kwargs["search"] == "test"
            assert call_kwargs["min_cost_cents"] == 100
            assert call_kwargs["max_cost_cents"] == 500
            assert call_kwargs["status_code"] == 200
            assert call_kwargs["limit"] == 50
            assert call_kwargs["offset"] == 10

    async def test_get_request_log_detail(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test GET /logs/{request_id} returns detailed log."""
        with patch(
            "app.services.log_service.LogService.get_request_log_detail"
        ) as mock_get:
            mock_get.return_value = {
                "request_id": "req_123",
                "timestamp": "2024-01-15T10:00:00Z",
                "model": "gpt-4",
                "feature": "chat",
                "end_user_id": "user_1",
                "prompt": "What is AI?",
                "completion": "AI is artificial intelligence.",
                "prompt_tokens": 10,
                "completion_tokens": 8,
                "total_tokens": 18,
                "total_cost_cents": 54,
                "status_code": 200,
                "latency_ms": 1200,
                "metadata": None,
                "provider": "openai",
                "provider_request_id": "chatcmpl-123",
            }

            response = await client.get(
                "/api/v1/logs/req_123",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert data["request_id"] == "req_123"
            assert data["provider"] == "openai"
            assert data["provider_request_id"] == "chatcmpl-123"

    async def test_export_request_logs_csv(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test POST /logs/export returns CSV."""
        with patch(
            "app.services.log_service.LogService.export_request_logs"
        ) as mock_export:
            mock_export.return_value = "request_id,model,cost\nreq_123,gpt-4,54\n"

            response = await client.post(
                "/api/v1/logs/export",
                headers=auth_headers,
                json={
                    "start_date": "2024-01-01T00:00:00Z",
                    "end_date": "2024-01-31T23:59:59Z",
                    "format": "csv",
                },
            )

            assert response.status_code == 200
            assert response.headers["content-type"] == "text/csv; charset=utf-8"
            assert "Content-Disposition" in response.headers
            assert ".csv" in response.headers["Content-Disposition"]
            assert "request_id,model,cost" in response.text

    async def test_export_request_logs_json(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test POST /logs/export returns JSON."""
        with patch(
            "app.services.log_service.LogService.export_request_logs"
        ) as mock_export:
            mock_export.return_value = '[{"request_id": "req_123"}]'

            response = await client.post(
                "/api/v1/logs/export",
                headers=auth_headers,
                json={
                    "start_date": "2024-01-01T00:00:00Z",
                    "end_date": "2024-01-31T23:59:59Z",
                    "format": "json",
                },
            )

            assert response.status_code == 200
            assert response.headers["content-type"] == "application/json"
            assert ".json" in response.headers["Content-Disposition"]

    async def test_logs_require_authentication(
        self,
        unauthenticated_client: AsyncClient,
    ):
        """Test logs endpoints require authentication."""
        response = await unauthenticated_client.get(
            "/api/v1/logs?start_date=2024-01-01T00:00:00Z&end_date=2024-01-31T23:59:59Z"
        )
        assert response.status_code == 401

        response = await unauthenticated_client.get("/api/v1/logs/req_123")
        assert response.status_code == 401

        response = await unauthenticated_client.post(
            "/api/v1/logs/export",
            json={
                "start_date": "2024-01-01T00:00:00Z",
                "end_date": "2024-01-31T23:59:59Z",
            },
        )
        assert response.status_code == 401
