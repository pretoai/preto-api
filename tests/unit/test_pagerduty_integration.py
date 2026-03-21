"""Tests for PagerDuty integration."""

from unittest.mock import AsyncMock, patch

import pytest

from app.services.integrations.pagerduty import (
    PAGERDUTY_EVENTS_URL,
    resolve_incident,
    trigger_incident,
)


class TestTriggerIncident:
    """Test PagerDuty trigger event."""

    @pytest.mark.asyncio
    async def test_trigger_event_v2_format(self):
        """Verify trigger event sends correct Events API v2 payload."""
        alert_event = {
            "type": "budget_threshold",
            "workspace_id": 42,
            "title": "Budget exceeded",
            "severity": "critical",
            "event_data": {"spend_usd": 150.0, "cap_usd": 100.0},
        }

        captured_payload = {}

        async def mock_post(url, json=None):
            captured_payload.update(json)
            resp = AsyncMock()
            resp.status_code = 202
            resp.json.return_value = {"status": "success", "dedup_key": "abc123"}
            return resp

        with patch("app.services.integrations.pagerduty.httpx.AsyncClient") as mock_client:
            instance = AsyncMock()
            instance.post = mock_post
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = instance

            result = await trigger_incident(
                routing_key="test-routing-key",
                alert_event=alert_event,
            )

        assert result["status_code"] == 202
        assert captured_payload["routing_key"] == "test-routing-key"
        assert captured_payload["event_action"] == "trigger"
        assert captured_payload["dedup_key"] == "preto-budget_threshold-42"
        assert captured_payload["payload"]["summary"] == "Budget exceeded"
        assert captured_payload["payload"]["severity"] == "critical"
        assert captured_payload["payload"]["source"] == "preto.ai"
        assert captured_payload["payload"]["custom_details"]["spend_usd"] == 150.0

    @pytest.mark.asyncio
    async def test_trigger_event_custom_dedup_key(self):
        """Custom dedup_key overrides the default."""
        captured_payload = {}

        async def mock_post(url, json=None):
            captured_payload.update(json)
            resp = AsyncMock()
            resp.status_code = 202
            resp.json.return_value = {"status": "success"}
            return resp

        with patch("app.services.integrations.pagerduty.httpx.AsyncClient") as mock_client:
            instance = AsyncMock()
            instance.post = mock_post
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = instance

            await trigger_incident(
                routing_key="key",
                alert_event={"type": "test", "title": "Test"},
                dedup_key="custom-dedup-123",
            )

        assert captured_payload["dedup_key"] == "custom-dedup-123"


class TestResolveIncident:
    """Test PagerDuty resolve event."""

    @pytest.mark.asyncio
    async def test_resolve_event(self):
        """Verify resolve event sends correct payload."""
        captured_payload = {}
        captured_url = None

        async def mock_post(url, json=None):
            nonlocal captured_url
            captured_url = url
            captured_payload.update(json)
            resp = AsyncMock()
            resp.status_code = 202
            resp.json.return_value = {"status": "success"}
            return resp

        with patch("app.services.integrations.pagerduty.httpx.AsyncClient") as mock_client:
            instance = AsyncMock()
            instance.post = mock_post
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = instance

            result = await resolve_incident(
                routing_key="test-key",
                dedup_key="preto-budget-42",
            )

        assert result["status_code"] == 202
        assert captured_url == PAGERDUTY_EVENTS_URL
        assert captured_payload["routing_key"] == "test-key"
        assert captured_payload["event_action"] == "resolve"
        assert captured_payload["dedup_key"] == "preto-budget-42"
