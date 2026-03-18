"""Pure unit tests for the RazorpayProvider.

No database required — all external I/O (Razorpay SDK client) is mocked.
"""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from app.services.payment_providers.base import CheckoutResult, WebhookEvent
from app.services.payment_providers.razorpay_provider import RazorpayProvider


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_provider() -> RazorpayProvider:
    """Return a RazorpayProvider with the SDK client replaced by a MagicMock."""
    with patch("app.services.payment_providers.razorpay_provider.razorpay.Client"):
        provider = RazorpayProvider()
    provider.client = MagicMock()
    return provider


def _compute_hmac(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# create_customer
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_customer_returns_id() -> None:
    """create_customer() passes correct payload and returns the customer ID."""
    provider = _make_provider()
    provider.client.customer.create.return_value = {"id": "cust_123"}

    result = await provider.create_customer(
        email="user@example.com",
        name="Test User",
        workspace_id=42,
    )

    assert result == "cust_123"
    provider.client.customer.create.assert_called_once_with(
        {
            "email": "user@example.com",
            "name": "Test User",
            "notes": {"workspace_id": "42"},
        }
    )


# ---------------------------------------------------------------------------
# create_checkout
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_returns_checkout_result() -> None:
    """create_checkout() maps the Razorpay subscription to a CheckoutResult."""
    provider = _make_provider()
    provider.client.subscription.create.return_value = {
        "id": "sub_123",
        "short_url": "https://rzp.io/pay/abc",
        "status": "created",
    }

    result = await provider.create_checkout(
        customer_id="cust_abc",
        plan_id="plan_xyz",
        workspace_id=7,
        success_url="https://app.preto.ai/billing?success",
        cancel_url="https://app.preto.ai/billing?cancel",
    )

    assert isinstance(result, CheckoutResult)
    assert result.checkout_url == "https://rzp.io/pay/abc"
    assert result.session_id == "sub_123"
    assert result.provider_customer_id == "cust_abc"
    assert result.metadata == {"subscription_status": "created"}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_falls_back_to_success_url() -> None:
    """When short_url is absent, checkout_url falls back to the success_url arg."""
    provider = _make_provider()
    provider.client.subscription.create.return_value = {
        "id": "sub_456",
        "status": "created",
        # short_url intentionally omitted
    }

    fallback_url = "https://app.preto.ai/billing?success"
    result = await provider.create_checkout(
        customer_id="cust_abc",
        plan_id="plan_xyz",
        workspace_id=7,
        success_url=fallback_url,
        cancel_url="https://app.preto.ai/billing?cancel",
    )

    assert result.checkout_url == fallback_url
    assert result.session_id == "sub_456"


# ---------------------------------------------------------------------------
# cancel_subscription
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_subscription_at_period_end() -> None:
    """cancel_subscription(at_period_end=True) passes cancel_at_cycle_end=1."""
    provider = _make_provider()
    provider.client.subscription.cancel.return_value = {
        "id": "sub_789",
        "status": "cancelled",
        "customer_id": "cust_abc",
        "cancel_at_cycle_end": 1,
    }

    result = await provider.cancel_subscription("sub_789", at_period_end=True)

    provider.client.subscription.cancel.assert_called_once_with(
        "sub_789", {"cancel_at_cycle_end": 1}
    )
    assert result.status == "cancelled"
    assert result.cancel_at_period_end is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_subscription_immediate() -> None:
    """cancel_subscription(at_period_end=False) passes cancel_at_cycle_end=0."""
    provider = _make_provider()
    provider.client.subscription.cancel.return_value = {
        "id": "sub_789",
        "status": "cancelled",
        "customer_id": "cust_abc",
        "cancel_at_cycle_end": 0,
    }

    await provider.cancel_subscription("sub_789", at_period_end=False)

    provider.client.subscription.cancel.assert_called_once_with(
        "sub_789", {"cancel_at_cycle_end": 0}
    )


# ---------------------------------------------------------------------------
# resume_subscription
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_resume_subscription_fetches_and_maps() -> None:
    """resume_subscription() calls fetch and maps the result."""
    provider = _make_provider()
    provider.client.subscription.fetch.return_value = {
        "id": "sub_789",
        "status": "active",
        "customer_id": "cust_abc",
        "cancel_at_cycle_end": 0,
    }

    result = await provider.resume_subscription("sub_789")

    provider.client.subscription.fetch.assert_called_once_with("sub_789")
    assert result.provider_subscription_id == "sub_789"
    assert result.status == "active"
    assert result.cancel_at_period_end is False


# ---------------------------------------------------------------------------
# verify_webhook
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_verify_webhook_valid_signature() -> None:
    """Valid HMAC-SHA256 signature passes verification and returns a WebhookEvent."""
    provider = _make_provider()
    secret = "my_webhook_secret_32chars_minimum!"
    payload_dict = {
        "id": "evt_001",
        "event": "subscription.activated",
        "payload": {
            "subscription": {
                "entity": {
                    "id": "sub_act",
                    "customer_id": "cust_abc",
                    "status": "active",
                    "plan_id": "plan_pro",
                }
            }
        },
    }
    raw_body = json.dumps(payload_dict).encode("utf-8")
    valid_sig = _compute_hmac(secret, raw_body)

    with patch("app.services.payment_providers.razorpay_provider.settings") as mock_settings:
        mock_settings.razorpay_webhook_secret = secret
        mock_settings.is_development = False

        event = provider.verify_webhook(raw_body, valid_sig)

    assert isinstance(event, WebhookEvent)
    assert event.event_id == "evt_001"
    assert event.event_type == "subscription.activated"
    assert event.provider_subscription_id == "sub_act"


@pytest.mark.unit
def test_verify_webhook_invalid_signature() -> None:
    """Invalid HMAC signature raises ValueError."""
    provider = _make_provider()
    secret = "my_webhook_secret_32chars_minimum!"
    raw_body = b'{"id":"evt_002","event":"payment.captured","payload":{}}'

    with patch("app.services.payment_providers.razorpay_provider.settings") as mock_settings:
        mock_settings.razorpay_webhook_secret = secret
        mock_settings.is_development = False

        with pytest.raises(ValueError, match="Invalid Razorpay webhook signature"):
            provider.verify_webhook(raw_body, "deadbeef_invalid_sig")


@pytest.mark.unit
def test_verify_webhook_no_secret_development() -> None:
    """In development mode with no secret configured, verification is skipped."""
    provider = _make_provider()
    payload_dict = {
        "id": "evt_dev",
        "event": "payment.captured",
        "payload": {},
    }
    raw_body = json.dumps(payload_dict).encode("utf-8")

    with patch("app.services.payment_providers.razorpay_provider.settings") as mock_settings:
        mock_settings.razorpay_webhook_secret = ""
        mock_settings.is_development = True

        # Should NOT raise — skips verification in dev mode
        event = provider.verify_webhook(raw_body, "any_sig_ignored")

    assert event.event_type == "payment.captured"


@pytest.mark.unit
def test_verify_webhook_no_secret_production_raises() -> None:
    """In production mode with no secret configured, a ValueError is raised."""
    provider = _make_provider()
    raw_body = b'{"id":"evt_prod","event":"payment.captured","payload":{}}'

    with patch("app.services.payment_providers.razorpay_provider.settings") as mock_settings:
        mock_settings.razorpay_webhook_secret = ""
        mock_settings.is_development = False

        with pytest.raises(ValueError, match="RAZORPAY_WEBHOOK_SECRET is not configured"):
            provider.verify_webhook(raw_body, "some_sig")


# ---------------------------------------------------------------------------
# _parse_event
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_parse_event_subscription_activated() -> None:
    """subscription.activated event is mapped to a WebhookEvent correctly."""
    provider = _make_provider()
    payload = {
        "id": "evt_sub_act",
        "event": "subscription.activated",
        "payload": {
            "subscription": {
                "entity": {
                    "id": "sub_xyz",
                    "customer_id": "cust_xyz",
                    "status": "active",
                    "plan_id": "plan_pro_monthly",
                    "cancel_at_cycle_end": 0,
                }
            }
        },
    }

    event = provider._parse_event(payload)

    assert event.event_id == "evt_sub_act"
    assert event.event_type == "subscription.activated"
    assert event.provider_subscription_id == "sub_xyz"
    assert event.provider_customer_id == "cust_xyz"
    assert event.status == "active"
    assert event.plan_id == "plan_pro_monthly"
    assert event.cancel_at_period_end is False
    assert event.current_period_start is None
    assert event.current_period_end is None


@pytest.mark.unit
def test_parse_event_payment_captured() -> None:
    """payment.captured event with empty subscription entity is mapped without error."""
    provider = _make_provider()
    payload = {
        "id": "evt_pay_cap",
        "event": "payment.captured",
        "payload": {},
    }

    event = provider._parse_event(payload)

    assert event.event_id == "evt_pay_cap"
    assert event.event_type == "payment.captured"
    assert event.provider_subscription_id is None
    assert event.provider_customer_id is None


@pytest.mark.unit
def test_parse_event_epoch_timestamps_converted() -> None:
    """current_start and current_end epoch integers are converted to datetime objects."""
    provider = _make_provider()

    # Use known epoch values
    epoch_start = 1_700_000_000  # 2023-11-14T…
    epoch_end = 1_702_678_400   # ~30 days later

    payload = {
        "id": "evt_ts",
        "event": "subscription.charged",
        "payload": {
            "subscription": {
                "entity": {
                    "id": "sub_ts",
                    "customer_id": "cust_ts",
                    "status": "active",
                    "plan_id": "plan_biz",
                    "current_start": epoch_start,
                    "current_end": epoch_end,
                }
            }
        },
    }

    event = provider._parse_event(payload)

    expected_start = datetime.fromtimestamp(epoch_start, tz=UTC)
    expected_end = datetime.fromtimestamp(epoch_end, tz=UTC)

    assert event.current_period_start == expected_start
    assert event.current_period_end == expected_end
    # Ensure they are timezone-aware
    assert event.current_period_start.tzinfo is not None
    assert event.current_period_end.tzinfo is not None


@pytest.mark.unit
def test_parse_event_cancel_at_cycle_end_true() -> None:
    """cancel_at_cycle_end=1 is mapped to cancel_at_period_end=True."""
    provider = _make_provider()
    payload = {
        "id": "evt_cancel_sched",
        "event": "subscription.updated",
        "payload": {
            "subscription": {
                "entity": {
                    "id": "sub_c",
                    "customer_id": "cust_c",
                    "status": "active",
                    "plan_id": "plan_pro",
                    "cancel_at_cycle_end": 1,
                }
            }
        },
    }

    event = provider._parse_event(payload)

    assert event.cancel_at_period_end is True


@pytest.mark.unit
def test_parse_event_uses_account_id_fallback_for_event_id() -> None:
    """When 'id' is absent, account_id is used as event_id fallback."""
    provider = _make_provider()
    payload = {
        "account_id": "acc_fallback",
        "event": "subscription.halted",
        "payload": {
            "subscription": {
                "entity": {
                    "id": "sub_halt",
                    "status": "halted",
                }
            }
        },
    }

    event = provider._parse_event(payload)

    assert event.event_id == "acc_fallback"
    assert event.event_type == "subscription.halted"
