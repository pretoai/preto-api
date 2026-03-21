"""Unit tests for NotificationDispatcher.

Tests Slack Block Kit delivery, webhook HMAC signing, email fan-out,
retry behavior, and Redis-based deduplication.
"""

import hashlib
import hmac
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.services.notification_dispatcher import NotificationDispatcher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_alert_event(**overrides) -> dict:
    """Create a sample alert event dict."""
    event = {
        "type": "budget_threshold",
        "title": "Budget Alert: 90% threshold reached",
        "message": "Workspace 'Acme' has used 90% of its $500 monthly budget.",
        "severity": "warning",
        "triggered_at": "2026-03-21T12:00:00+00:00",
    }
    event.update(overrides)
    return event


def _make_alert_rule(**overrides) -> SimpleNamespace:
    """Create a mock alert rule with sensible defaults."""
    defaults = {
        "id": 42,
        "workspace_id": 1,
        "channels": ["email", "slack", "webhook"],
        "email_recipients": ["admin@acme.com"],
        "slack_webhook_url": "https://hooks.slack.com/services/T00/B00/xxx",
        "webhook_url": "https://acme.com/alerts",
        "webhook_secret": "supersecret",
        "cooldown_minutes": 60,
        "is_active": True,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


# ---------------------------------------------------------------------------
# Slack tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_slack_success() -> None:
    """TC-ND-U-001: Successful Slack notification sends Block Kit payload."""
    dispatcher = NotificationDispatcher()
    alert_event = _make_alert_event()

    mock_response = httpx.Response(200, request=httpx.Request("POST", "https://hooks.slack.com"))

    with patch("app.services.notification_dispatcher.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        result = await dispatcher.send_slack(
            "https://hooks.slack.com/services/T00/B00/xxx",
            alert_event,
        )

    assert result is True
    mock_client.post.assert_awaited_once()
    call_kwargs = mock_client.post.call_args
    payload = call_kwargs.kwargs.get("json") or call_kwargs[1].get("json")
    # Verify Block Kit structure
    assert "blocks" in payload
    blocks = payload["blocks"]
    assert blocks[0]["type"] == "header"
    assert blocks[1]["type"] == "section"
    assert blocks[2]["type"] == "context"
    assert "Budget Alert" in blocks[0]["text"]["text"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_slack_failure_retries() -> None:
    """TC-ND-U-002: Slack 500 responses trigger 3 retry attempts."""
    dispatcher = NotificationDispatcher()
    alert_event = _make_alert_event()

    mock_response = httpx.Response(500, request=httpx.Request("POST", "https://hooks.slack.com"))

    with patch("app.services.notification_dispatcher.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        with patch("asyncio.sleep", new_callable=AsyncMock):
            result = await dispatcher.send_slack(
                "https://hooks.slack.com/services/T00/B00/xxx",
                alert_event,
            )

    assert result is False
    assert mock_client.post.await_count == 3


# ---------------------------------------------------------------------------
# Webhook tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_webhook_hmac_signature() -> None:
    """TC-ND-U-003: Webhook request includes correct HMAC-SHA256 signature."""
    dispatcher = NotificationDispatcher()
    payload = {"type": "budget_threshold", "amount": 450.0}
    secret = "mysecret"

    expected_sig = hmac.new(
        secret.encode(),
        json.dumps(payload).encode(),
        hashlib.sha256,
    ).hexdigest()

    mock_response = httpx.Response(200, request=httpx.Request("POST", "https://acme.com"))

    with patch("app.services.notification_dispatcher.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        result = await dispatcher.send_webhook(
            "https://acme.com/alerts",
            secret,
            payload,
        )

    assert result is True
    call_kwargs = mock_client.post.call_args
    headers = call_kwargs.kwargs.get("headers") or call_kwargs[1].get("headers")
    assert headers["X-Preto-Signature"] == expected_sig


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_webhook_timeout() -> None:
    """TC-ND-U-004: Webhook timeout returns False gracefully."""
    dispatcher = NotificationDispatcher()

    with patch("app.services.notification_dispatcher.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.side_effect = httpx.TimeoutException("Connection timed out")
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        with patch("asyncio.sleep", new_callable=AsyncMock):
            result = await dispatcher.send_webhook(
                "https://acme.com/alerts",
                "secret",
                {"event": "test"},
            )

    assert result is False
    assert mock_client.post.await_count == 3


# ---------------------------------------------------------------------------
# Dispatch fan-out tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_dispatch_fans_out_to_all_channels() -> None:
    """TC-ND-U-005: dispatch() calls email, slack, and webhook when all configured."""
    dispatcher = NotificationDispatcher()
    rule = _make_alert_rule()
    alert_event = _make_alert_event()

    with (
        patch.object(dispatcher, "send_email", new_callable=AsyncMock, return_value=True) as mock_email,
        patch.object(dispatcher, "send_slack", new_callable=AsyncMock, return_value=True) as mock_slack,
        patch.object(dispatcher, "send_webhook", new_callable=AsyncMock, return_value=True) as mock_webhook,
        patch("app.services.notification_dispatcher.cache_key_exists", new_callable=AsyncMock, return_value=False),
        patch("app.services.notification_dispatcher.set_cache", new_callable=AsyncMock),
    ):
        results = await dispatcher.dispatch(rule, alert_event)

    assert results["email"] is True
    assert results["slack"] is True
    assert results["webhook"] is True
    mock_email.assert_awaited_once()
    mock_slack.assert_awaited_once()
    mock_webhook.assert_awaited_once()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_dispatch_dedup_within_window() -> None:
    """TC-ND-U-006: Same alert fired twice within cooldown only delivers once."""
    dispatcher = NotificationDispatcher()
    rule = _make_alert_rule(cooldown_minutes=60)
    alert_event = _make_alert_event()

    with (
        patch.object(dispatcher, "send_email", new_callable=AsyncMock, return_value=True) as mock_email,
        patch.object(dispatcher, "send_slack", new_callable=AsyncMock, return_value=True),
        patch.object(dispatcher, "send_webhook", new_callable=AsyncMock, return_value=True),
        patch("app.services.notification_dispatcher.cache_key_exists", new_callable=AsyncMock) as mock_exists,
        patch("app.services.notification_dispatcher.set_cache", new_callable=AsyncMock) as mock_set,
    ):
        # First call: not deduplicated
        mock_exists.return_value = False
        results_1 = await dispatcher.dispatch(rule, alert_event)

        # Second call: deduplicated (cache key now exists)
        mock_exists.return_value = True
        results_2 = await dispatcher.dispatch(rule, alert_event)

    # First dispatch should have sent email
    assert "email" in results_1
    assert results_1["email"] is True

    # Second dispatch should be deduplicated
    assert results_2 == {"deduplicated": True}

    # Email should only have been called once (during first dispatch)
    assert mock_email.await_count == 1

    # set_cache should have been called once with the dedup key and TTL
    mock_set.assert_awaited_once()
    call_args = mock_set.call_args
    assert "alert_dedup:42:budget_threshold" in call_args[0][0]
    assert call_args[1]["ttl"] == 3600  # 60 minutes * 60 seconds
