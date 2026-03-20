"""Unit tests for routing fields in log schemas.

Verifies that RequestLogResponse and RequestLogDetailResponse accept
routing fields and have correct defaults.
"""

import pytest

from app.schemas.logs import RequestLogDetailResponse, RequestLogResponse


@pytest.mark.unit
class TestRequestLogResponseRoutingFields:
    """Tests for routing fields in RequestLogResponse schema."""

    def test_routing_fields_present_when_routed(self):
        """Schema should accept and serialize routing fields."""
        data = RequestLogResponse(
            request_id="req_001",
            timestamp="2026-03-20T10:00:00Z",
            model="gpt-4",
            feature="chat",
            end_user_id="user_1",
            prompt="Hello",
            completion="Hi there",
            prompt_tokens=10,
            completion_tokens=8,
            total_tokens=18,
            total_cost_cents=54,
            status_code=200,
            latency_ms=350,
            metadata=None,
            model_requested="gpt-4",
            model_routed="gpt-4o-mini",
            routing_applied=True,
            routing_reason="rule:simple_task",
            routing_confidence=0.87,
        )

        assert data.model_requested == "gpt-4"
        assert data.model_routed == "gpt-4o-mini"
        assert data.routing_applied is True
        assert data.routing_reason == "rule:simple_task"
        assert data.routing_confidence == pytest.approx(0.87)

    def test_routing_fields_default_to_none_and_false(self):
        """Schema should have sensible defaults when routing fields are omitted."""
        data = RequestLogResponse(
            request_id="req_002",
            timestamp="2026-03-20T10:00:00Z",
            model="gpt-4",
            feature=None,
            end_user_id=None,
            prompt="Hello",
            completion="Hi",
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            total_cost_cents=30,
            status_code=200,
            latency_ms=200,
            metadata=None,
        )

        assert data.model_requested is None
        assert data.model_routed is None
        assert data.routing_applied is False
        assert data.routing_reason is None
        assert data.routing_confidence is None

    def test_routing_fields_in_serialized_output(self):
        """model_dump() should include all routing fields."""
        data = RequestLogResponse(
            request_id="req_003",
            timestamp="2026-03-20T10:00:00Z",
            model="gpt-4",
            feature=None,
            end_user_id=None,
            prompt="Test",
            completion="OK",
            prompt_tokens=5,
            completion_tokens=2,
            total_tokens=7,
            total_cost_cents=10,
            status_code=200,
            latency_ms=100,
            metadata=None,
            model_requested="gpt-4",
            model_routed="gpt-4o-mini",
            routing_applied=True,
            routing_reason="rule:short",
            routing_confidence=0.95,
        )

        dumped = data.model_dump()
        assert "model_requested" in dumped
        assert "model_routed" in dumped
        assert "routing_applied" in dumped
        assert "routing_reason" in dumped
        assert "routing_confidence" in dumped


@pytest.mark.unit
class TestRequestLogDetailResponseRoutingFields:
    """Tests for routing fields in RequestLogDetailResponse (inherits from RequestLogResponse)."""

    def test_detail_response_includes_routing_and_provider_fields(self):
        """Detail response should have both provider and routing fields."""
        data = RequestLogDetailResponse(
            request_id="req_004",
            timestamp="2026-03-20T10:00:00Z",
            model="gpt-4",
            feature="chat",
            end_user_id="user_1",
            prompt="Explain routing",
            completion="Routing redirects...",
            prompt_tokens=15,
            completion_tokens=12,
            total_tokens=27,
            total_cost_cents=8,
            status_code=200,
            latency_ms=200,
            metadata=None,
            provider="openai",
            provider_request_id="chatcmpl-abc",
            model_requested="gpt-4",
            model_routed="gpt-4o-mini",
            routing_applied=True,
            routing_reason="rule:simple",
            routing_confidence=0.92,
        )

        assert data.provider == "openai"
        assert data.model_routed == "gpt-4o-mini"
        assert data.routing_applied is True

    def test_detail_response_defaults_without_routing(self):
        """Detail response without routing fields should use defaults."""
        data = RequestLogDetailResponse(
            request_id="req_005",
            timestamp="2026-03-20T10:00:00Z",
            model="gpt-4",
            feature=None,
            end_user_id=None,
            prompt="Hello",
            completion="Hi",
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            total_cost_cents=30,
            status_code=200,
            latency_ms=300,
            metadata=None,
            provider="openai",
            provider_request_id=None,
        )

        assert data.routing_applied is False
        assert data.model_requested is None
        assert data.model_routed is None
