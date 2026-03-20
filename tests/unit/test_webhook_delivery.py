"""Tests for webhook delivery service."""

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.services.webhook_delivery_service import WebhookDeliveryService


@pytest.fixture
def service():
    return WebhookDeliveryService()


class TestHmacSignature:
    """Test HMAC signature calculation."""

    @pytest.mark.asyncio
    async def test_hmac_signature_calculation(self, service):
        """Verify the HMAC-SHA256 signature is correctly computed and sent."""
        secret = "test-secret-key"
        payload = {"type": "test.ping", "message": "hello"}
        body = json.dumps(payload, default=str)
        expected_sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()

        captured_headers = {}

        async def mock_post(url, content=None, headers=None):
            captured_headers.update(headers)
            resp = AsyncMock()
            resp.status_code = 200
            return resp

        with patch("app.services.webhook_delivery_service.httpx.AsyncClient") as mock_client:
            instance = AsyncMock()
            instance.post = mock_post
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = instance

            with patch.object(service, "_log_delivery", new_callable=AsyncMock):
                result = await service.deliver(
                    url="https://example.com/webhook",
                    secret=secret,
                    event_type="test.ping",
                    payload=payload,
                )

        assert result["success"] is True
        assert captured_headers["X-Preto-Signature"] == expected_sig
        assert captured_headers["X-Preto-Event"] == "test.ping"


class TestRetryBehavior:
    """Test retry logic."""

    @pytest.mark.asyncio
    async def test_retry_on_5xx(self, service):
        """5xx responses should be retried up to 3 times."""
        call_count = 0

        async def mock_post(url, content=None, headers=None):
            nonlocal call_count
            call_count += 1
            resp = AsyncMock()
            resp.status_code = 502
            return resp

        with patch("app.services.webhook_delivery_service.httpx.AsyncClient") as mock_client:
            instance = AsyncMock()
            instance.post = mock_post
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = instance

            with patch.object(service, "_log_delivery", new_callable=AsyncMock):
                with patch("app.services.webhook_delivery_service.asyncio.sleep", new_callable=AsyncMock):
                    result = await service.deliver(
                        url="https://example.com/webhook",
                        secret="secret",
                        event_type="test",
                        payload={},
                    )

        assert result["success"] is False
        assert call_count == 3
        assert result["attempts"] == 3

    @pytest.mark.asyncio
    async def test_no_retry_on_4xx(self, service):
        """4xx responses should NOT be retried."""
        call_count = 0

        async def mock_post(url, content=None, headers=None):
            nonlocal call_count
            call_count += 1
            resp = AsyncMock()
            resp.status_code = 404
            return resp

        with patch("app.services.webhook_delivery_service.httpx.AsyncClient") as mock_client:
            instance = AsyncMock()
            instance.post = mock_post
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            mock_client.return_value = instance

            with patch.object(service, "_log_delivery", new_callable=AsyncMock):
                result = await service.deliver(
                    url="https://example.com/webhook",
                    secret="secret",
                    event_type="test",
                    payload={},
                )

        assert result["success"] is False
        assert call_count == 1
        assert result["attempts"] == 1
        assert result["status_code"] == 404
