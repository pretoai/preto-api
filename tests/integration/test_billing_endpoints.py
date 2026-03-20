"""
Integration tests for billing endpoints.

TC-BILL-I-001 through TC-BILL-I-012.

Uses mocked auth (client fixture from integration/conftest.py) + SQLite DB.
BillingService calls are patched to avoid external provider dependencies.

Permission map (from constants.py):
  billing:update — OWNER only
  billing:read   — OWNER, ADMIN
  workspace:read — OWNER, ADMIN, MEMBER, VIEWER

Key endpoints:
  GET    /billing              — workspace:read (all roles)
  GET    /billing/info         — workspace:read (deprecated)
  GET    /billing/invoices     — billing:read
  POST   /billing/checkout     — billing:update (OWNER only)
  POST   /billing/downgrade    — billing:update (OWNER only)
  POST   /billing/downgrade/cancel — billing:update (OWNER only)
  GET    /billing/portal       — billing:update (OWNER only)
  POST   /billing/webhook/razorpay — unauthenticated
  POST   /billing/webhook      — unauthenticated (legacy Stripe)
"""

import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.mark.asyncio
class TestGetBilling:
    """Tests for GET /api/v1/billing."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-001: GET /billing → 200
    # -----------------------------------------------------------------------

    async def test_get_billing_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-BILL-I-001: GET /billing returns 200 with plan and usage info."""
        response = await client.get(
            "/api/v1/billing",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        # The endpoint reads from workspace object (mocked) + ClickHouse (autouse mock)
        assert "plan" in data
        assert "usage" in data
        assert "seats" in data


@pytest.mark.asyncio
class TestGetBillingInfo:
    """Tests for GET /api/v1/billing/info (deprecated)."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-002: GET /billing/info → 200
    # -----------------------------------------------------------------------

    async def test_get_billing_info_deprecated_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-BILL-I-002: GET /billing/info (deprecated) returns 200."""
        mock_billing = {
            "workspace_id": 1,
            "current_plan": "pro",
            "stripe_customer_id": None,
            "stripe_subscription_id": None,
            "razorpay_customer_id": None,
            "plan_limits": {"max_requests_per_month": 1000000},
            "billing_portal_url": None,
            "subscription": None,
            "seats_used": 1,
            "seats_limit": 5,
        }

        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.get_billing_info = AsyncMock(return_value=mock_billing)

            response = await client.get(
                "/api/v1/billing/info",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["current_plan"] == "pro"
        assert data["workspace_id"] == 1


@pytest.mark.asyncio
class TestCheckout:
    """Tests for POST /api/v1/billing/checkout."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-003: POST /billing/checkout → 200 for owner
    # -----------------------------------------------------------------------

    async def test_create_checkout_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-BILL-I-003: POST /billing/checkout creates checkout session for owner."""
        mock_checkout = {
            "checkout_url": "https://razorpay.com/checkout/sub_abc123",
            "session_id": "sub_abc123",
            "provider": "razorpay",
        }

        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.create_checkout = AsyncMock(return_value=mock_checkout)

            response = await client.post(
                "/api/v1/billing/checkout",
                headers=auth_headers,
                json={"plan": "business"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["checkout_url"] == "https://razorpay.com/checkout/sub_abc123"
        assert data["session_id"] == "sub_abc123"
        assert data["provider"] == "razorpay"

    # -----------------------------------------------------------------------
    # TC-BILL-I-004: POST /billing/checkout → 403 for non-owner
    # -----------------------------------------------------------------------

    async def test_create_checkout_non_owner_forbidden(
        self,
        unauthenticated_client: AsyncClient,
        auth_headers: dict,
        db_session,
    ) -> None:
        """TC-BILL-I-004: Non-owner (admin/viewer) cannot create checkout session (403)."""
        from app.api.deps import get_current_member, get_current_user, get_current_workspace
        from app.main import app
        from app.models.user import User

        mock_user = MagicMock(spec=User)
        mock_user.id = 50
        mock_user.email = "admin@example.com"
        mock_user.is_active = True
        mock_user.email_verified = True

        mock_member = MagicMock()
        mock_member.role = "admin"  # admin does NOT have billing:update
        mock_member.workspace_id = 1
        mock_member.user_id = 50

        mock_workspace = MagicMock()
        mock_workspace.id = 1
        mock_workspace.plan = "pro"

        app.dependency_overrides[get_current_user] = lambda: mock_user
        app.dependency_overrides[get_current_workspace] = lambda: mock_workspace
        app.dependency_overrides[get_current_member] = lambda: mock_member

        try:
            response = await unauthenticated_client.post(
                "/api/v1/billing/checkout",
                headers=auth_headers,
                json={"plan": "business"},
            )
            assert response.status_code == 403
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            app.dependency_overrides.pop(get_current_workspace, None)
            app.dependency_overrides.pop(get_current_member, None)


@pytest.mark.asyncio
class TestDowngrade:
    """Tests for POST /api/v1/billing/downgrade."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-005: POST /billing/downgrade → 200
    # -----------------------------------------------------------------------

    async def test_downgrade_to_free_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-BILL-I-005: POST /billing/downgrade schedules plan downgrade for owner."""
        mock_result = {
            "status": "scheduled",
            "message": "Downgrade to free plan scheduled at period end.",
            "plan": "free",
            "effective_date": "2024-02-01T00:00:00",
        }

        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.schedule_downgrade = AsyncMock(return_value=mock_result)

            response = await client.post(
                "/api/v1/billing/downgrade",
                headers=auth_headers,
                json={"plan": "free"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "scheduled"
        assert data["plan"] == "free"

    # -----------------------------------------------------------------------
    # TC-BILL-I-006: POST /billing/downgrade/cancel → 200
    # -----------------------------------------------------------------------

    async def test_cancel_scheduled_downgrade_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-BILL-I-006: POST /billing/downgrade/cancel cancels scheduled downgrade."""
        mock_result = {
            "status": "cancelled",
            "message": "Scheduled downgrade cancelled.",
        }

        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.cancel_scheduled_downgrade = AsyncMock(return_value=mock_result)

            response = await client.post(
                "/api/v1/billing/downgrade/cancel",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "cancelled"


@pytest.mark.asyncio
class TestBillingPortal:
    """Tests for GET /api/v1/billing/portal."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-007: GET /billing/portal → 200
    # -----------------------------------------------------------------------

    async def test_get_portal_url_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-BILL-I-007: GET /billing/portal returns 200 with portal URL (may be null)."""
        # workspace fixture has no stripe_customer_id by default → portal_url is None
        workspace.stripe_customer_id = None

        response = await client.get(
            "/api/v1/billing/portal",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert "portal_url" in data

    async def test_get_portal_url_200_with_stripe_id(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """GET /billing/portal returns Stripe URL when stripe_customer_id is set."""
        workspace.stripe_customer_id = "cus_abc123"

        response = await client.get(
            "/api/v1/billing/portal",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["portal_url"] is not None
        assert "cus_abc123" in data["portal_url"]


@pytest.mark.asyncio
class TestGetInvoices:
    """Tests for GET /api/v1/billing/invoices."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-008: GET /billing/invoices → 200 for owner
    # -----------------------------------------------------------------------

    async def test_get_invoices_200(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ) -> None:
        """TC-BILL-I-008: GET /billing/invoices returns 200 with invoice list."""
        response = await client.get(
            "/api/v1/billing/invoices",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        # Endpoint currently returns [] (Razorpay not yet integrated)
        assert isinstance(data, list)


@pytest.mark.asyncio
class TestRazorpayWebhook:
    """Tests for POST /api/v1/billing/webhook/razorpay (unauthenticated)."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-009: POST /billing/webhook/razorpay → 200
    # -----------------------------------------------------------------------

    async def test_razorpay_webhook_200(
        self,
        unauthenticated_client: AsyncClient,
    ) -> None:
        """TC-BILL-I-009: POST /billing/webhook/razorpay processes event (unauthenticated)."""
        mock_result = {
            "status": "processed",
            "event_type": "subscription.activated",
            "event_id": "evt_razorpay_001",
            "action": "activate_subscription",
            "workspace_id": 1,
            "plan": "pro",
            "reason": None,
        }

        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.process_webhook = AsyncMock(return_value=mock_result)

            response = await unauthenticated_client.post(
                "/api/v1/billing/webhook/razorpay",
                headers={"x-razorpay-signature": "test_signature"},
                content=b'{"event": "subscription.activated"}',
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "processed"
        assert data["event_type"] == "subscription.activated"
        assert data["event_id"] == "evt_razorpay_001"

    # -----------------------------------------------------------------------
    # TC-BILL-I-010: POST /billing/webhook/razorpay → 400 on invalid signature
    # -----------------------------------------------------------------------

    async def test_razorpay_webhook_400_invalid_signature(
        self,
        unauthenticated_client: AsyncClient,
    ) -> None:
        """TC-BILL-I-010: Razorpay webhook returns 400 on invalid signature."""
        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.process_webhook = AsyncMock(
                side_effect=ValueError("Invalid webhook signature")
            )

            response = await unauthenticated_client.post(
                "/api/v1/billing/webhook/razorpay",
                headers={"x-razorpay-signature": "bad_signature"},
                content=b'{"event": "subscription.activated"}',
            )

        assert response.status_code == 400
        assert "invalid" in response.json()["detail"].lower()


@pytest.mark.asyncio
class TestStripeWebhook:
    """Tests for POST /api/v1/billing/webhook (legacy Stripe, unauthenticated)."""

    # -----------------------------------------------------------------------
    # TC-BILL-I-011: POST /billing/webhook → 200
    # -----------------------------------------------------------------------

    async def test_stripe_webhook_200(
        self,
        unauthenticated_client: AsyncClient,
    ) -> None:
        """TC-BILL-I-011: POST /billing/webhook processes Stripe event (unauthenticated)."""
        mock_result = {
            "status": "processed",
            "event_type": "customer.subscription.updated",
            "event_id": "evt_stripe_001",
            "action": "update_subscription",
            "workspace_id": 1,
            "plan": "pro",
            "reason": None,
        }

        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.handle_stripe_webhook = AsyncMock(return_value=mock_result)

            response = await unauthenticated_client.post(
                "/api/v1/billing/webhook",
                headers={"stripe-signature": "t=12345,v1=abc123"},
                content=b'{"type": "customer.subscription.updated"}',
            )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "processed"
        assert data["event_type"] == "customer.subscription.updated"
        assert data["event_id"] == "evt_stripe_001"

    # -----------------------------------------------------------------------
    # TC-BILL-I-012: POST /billing/webhook → 400 on Stripe signature failure
    # -----------------------------------------------------------------------

    async def test_stripe_webhook_400_invalid_signature(
        self,
        unauthenticated_client: AsyncClient,
    ) -> None:
        """TC-BILL-I-012: Stripe webhook returns 400 when signature validation fails."""
        with patch("app.api.v1.billing.BillingService") as MockService:
            instance = MockService.return_value
            instance.handle_stripe_webhook = AsyncMock(
                side_effect=ValueError("Invalid Stripe signature")
            )

            response = await unauthenticated_client.post(
                "/api/v1/billing/webhook",
                headers={"stripe-signature": "bad_sig"},
                content=b'{"type": "some.event"}',
            )

        assert response.status_code == 400
        assert "invalid" in response.json()["detail"].lower()
