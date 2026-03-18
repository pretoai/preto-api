"""Unit tests for BillingService.

Uses SQLite in-memory DB (via the db_session fixture from tests/conftest.py) and
mocks the payment provider via patch("app.services.billing_service.get_payment_provider").
No real Razorpay or Redis calls are made.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workspace import Workspace
from app.repositories.subscription_repo import SubscriptionRepository
from app.repositories.workspace_repo import WorkspaceRepository
from app.services.billing_service import BillingService
from app.services.payment_providers.base import CheckoutResult, SubscriptionResult, WebhookEvent


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


async def _create_workspace(
    db_session: AsyncSession,
    *,
    name: str = "Test Workspace",
    slug: str = "test-ws",
    plan: str = "free",
    razorpay_customer_id: str | None = None,
) -> Workspace:
    """Helper: create and persist a Workspace row via the repository."""
    ws_repo = WorkspaceRepository(db_session)
    ws = await ws_repo.create(
        name=name,
        slug=slug,
        plan=plan,
        razorpay_customer_id=razorpay_customer_id,
    )
    await db_session.commit()
    await db_session.refresh(ws)
    return ws


def _mock_provider(
    customer_id: str = "cust_new",
    checkout_url: str = "https://rzp.io/pay/test",
    session_id: str = "sub_test_123",
) -> MagicMock:
    """Return a MagicMock payment provider pre-configured with sensible defaults."""
    provider = MagicMock()
    provider.create_customer = AsyncMock(return_value=customer_id)
    provider.create_checkout = AsyncMock(
        return_value=CheckoutResult(
            checkout_url=checkout_url,
            session_id=session_id,
            provider_customer_id=customer_id,
        )
    )
    provider.cancel_subscription = AsyncMock(
        return_value=SubscriptionResult(
            provider_subscription_id="sub_test_123",
            provider_customer_id=customer_id,
            status="cancelled",
            cancel_at_period_end=True,
            current_period_end=datetime(2026, 4, 18, tzinfo=UTC),
        )
    )
    provider.resume_subscription = AsyncMock(
        return_value=SubscriptionResult(
            provider_subscription_id="sub_test_123",
            provider_customer_id=customer_id,
            status="active",
            cancel_at_period_end=False,
        )
    )
    return provider


# ---------------------------------------------------------------------------
# create_checkout tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_new_customer(db_session: AsyncSession) -> None:
    """Workspace without a razorpay_customer_id: create_customer is called, result returned."""
    ws = await _create_workspace(db_session, slug="ws-new-cust")
    provider = _mock_provider(customer_id="cust_brand_new")

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""
        mock_settings.frontend_billing_success_url = "https://app.preto.ai/billing?success"
        mock_settings.frontend_billing_cancel_url = "https://app.preto.ai/billing?cancel"

        service = BillingService(db_session)
        result = await service.create_checkout(
            workspace_id=ws.id,
            target_plan="pro",
            owner_email="owner@example.com",
            owner_name="Owner Name",
        )

    provider.create_customer.assert_awaited_once_with(
        email="owner@example.com",
        name="Owner Name",
        workspace_id=ws.id,
    )
    provider.create_checkout.assert_awaited_once()

    assert result["checkout_url"] == "https://rzp.io/pay/test"
    assert result["session_id"] == "sub_test_123"
    assert result["provider"] == "razorpay"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_existing_customer(db_session: AsyncSession) -> None:
    """Workspace that already has a razorpay_customer_id: create_customer is NOT called."""
    ws = await _create_workspace(
        db_session,
        slug="ws-existing-cust",
        razorpay_customer_id="cust_already_there",
    )
    provider = _mock_provider(customer_id="cust_already_there")

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""
        mock_settings.frontend_billing_success_url = "https://app.preto.ai/billing?success"
        mock_settings.frontend_billing_cancel_url = "https://app.preto.ai/billing?cancel"

        service = BillingService(db_session)
        result = await service.create_checkout(
            workspace_id=ws.id,
            target_plan="pro",
            owner_email="owner@example.com",
            owner_name="Owner Name",
        )

    provider.create_customer.assert_not_awaited()
    provider.create_checkout.assert_awaited_once()
    assert result["checkout_url"] == "https://rzp.io/pay/test"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_workspace_not_found_raises(db_session: AsyncSession) -> None:
    """create_checkout() raises ValueError when the workspace ID doesn't exist."""
    provider = _mock_provider()

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""
        mock_settings.frontend_billing_success_url = "https://app.preto.ai/billing?success"
        mock_settings.frontend_billing_cancel_url = "https://app.preto.ai/billing?cancel"

        service = BillingService(db_session)
        with pytest.raises(ValueError, match="Workspace not found"):
            await service.create_checkout(
                workspace_id=999999,
                target_plan="pro",
                owner_email="owner@example.com",
                owner_name="Owner Name",
            )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_free_plan_raises(db_session: AsyncSession) -> None:
    """create_checkout() with target_plan='free' raises ValueError."""
    ws = await _create_workspace(db_session, slug="ws-free-plan")
    provider = _mock_provider()

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""
        mock_settings.frontend_billing_success_url = "https://app.preto.ai/billing?success"
        mock_settings.frontend_billing_cancel_url = "https://app.preto.ai/billing?cancel"

        service = BillingService(db_session)
        with pytest.raises(ValueError, match="Cannot checkout for free plan"):
            await service.create_checkout(
                workspace_id=ws.id,
                target_plan="free",
                owner_email="owner@example.com",
                owner_name="Owner Name",
            )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_unknown_plan_raises(db_session: AsyncSession) -> None:
    """create_checkout() with an unrecognized plan name raises ValueError."""
    ws = await _create_workspace(db_session, slug="ws-bad-plan")
    provider = _mock_provider()

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""
        mock_settings.frontend_billing_success_url = "https://app.preto.ai/billing?success"
        mock_settings.frontend_billing_cancel_url = "https://app.preto.ai/billing?cancel"

        service = BillingService(db_session)
        with pytest.raises(ValueError, match="Unknown plan"):
            await service.create_checkout(
                workspace_id=ws.id,
                target_plan="enterprise",  # not a valid PlanTier
                owner_email="owner@example.com",
                owner_name="Owner Name",
            )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_checkout_no_provider_plan_id_raises(db_session: AsyncSession) -> None:
    """create_checkout() raises ValueError when no provider plan ID is configured."""
    ws = await _create_workspace(db_session, slug="ws-no-plan-id")
    provider = _mock_provider()

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        # Deliberately leave plan IDs empty so lookup returns None
        mock_settings.razorpay_plan_id_pro = ""
        mock_settings.razorpay_plan_id_business = ""
        mock_settings.razorpay_plan_id_scale = ""
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""
        mock_settings.frontend_billing_success_url = "https://app.preto.ai/billing?success"
        mock_settings.frontend_billing_cancel_url = "https://app.preto.ai/billing?cancel"

        service = BillingService(db_session)
        with pytest.raises(ValueError, match="No provider plan ID configured"):
            await service.create_checkout(
                workspace_id=ws.id,
                target_plan="pro",
                owner_email="owner@example.com",
                owner_name="Owner Name",
            )


# ---------------------------------------------------------------------------
# cancel_subscription / schedule_downgrade tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_subscription_success(db_session: AsyncSession) -> None:
    """schedule_downgrade() with an active subscription calls provider.cancel_subscription."""
    ws = await _create_workspace(db_session, slug="ws-cancel-sub", plan="pro")
    provider = _mock_provider()

    # Create an active subscription record in DB
    sub_repo = SubscriptionRepository(db_session)
    subscription = await sub_repo.create(
        workspace_id=ws.id,
        provider="razorpay",
        provider_subscription_id="sub_active_001",
        provider_customer_id="cust_xyz",
        provider_plan_id="plan_pro_rzp",
        plan="pro",
        status="active",
    )
    await db_session.commit()

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""

        service = BillingService(db_session)
        result = await service.schedule_downgrade(
            workspace_id=ws.id,
            target_plan="free",
        )

    provider.cancel_subscription.assert_awaited_once_with(
        "sub_active_001", at_period_end=True
    )
    assert result["status"] == "scheduled"
    assert result["plan"] == "free"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_subscription_no_active_sub_immediate_downgrade(
    db_session: AsyncSession,
) -> None:
    """schedule_downgrade() with no active subscription immediately updates the plan."""
    ws = await _create_workspace(db_session, slug="ws-immediate-downgrade", plan="pro")
    provider = _mock_provider()

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""

        service = BillingService(db_session)
        result = await service.schedule_downgrade(
            workspace_id=ws.id,
            target_plan="free",
        )

    provider.cancel_subscription.assert_not_awaited()
    assert result["status"] == "immediate"
    assert result["plan"] == "free"


# ---------------------------------------------------------------------------
# downgrade_to_free (via cancel_scheduled_downgrade revert / direct workspace update)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_downgrade_to_free_clears_plan(db_session: AsyncSession) -> None:
    """Immediate downgrade to free (no active subscription) sets workspace.plan to 'free'."""
    ws = await _create_workspace(db_session, slug="ws-to-free", plan="business")
    provider = _mock_provider()

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""

        service = BillingService(db_session)
        result = await service.schedule_downgrade(workspace_id=ws.id, target_plan="free")

    assert result["plan"] == "free"
    assert result["status"] == "immediate"

    # Confirm in DB
    ws_repo = WorkspaceRepository(db_session)
    updated_ws = await ws_repo.get_by_id(ws.id)
    assert updated_ws is not None
    assert updated_ws.plan == "free"


# ---------------------------------------------------------------------------
# handle_webhook / process_webhook tests
# ---------------------------------------------------------------------------


def _make_webhook_event(
    event_type: str = "subscription.activated",
    event_id: str = "evt_001",
    provider_subscription_id: str | None = "sub_wh_001",
    provider_customer_id: str | None = "cust_wh_001",
    plan_id: str | None = "plan_pro_rzp",
    status: str | None = "active",
) -> WebhookEvent:
    return WebhookEvent(
        event_id=event_id,
        event_type=event_type,
        provider_subscription_id=provider_subscription_id,
        provider_customer_id=provider_customer_id,
        status=status,
        plan_id=plan_id,
        current_period_start=datetime(2026, 3, 18, tzinfo=UTC),
        current_period_end=datetime(2026, 4, 18, tzinfo=UTC),
        cancel_at_period_end=False,
        raw={},
    )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_handle_webhook_subscription_activated(db_session: AsyncSession) -> None:
    """process_webhook() with subscription.activated updates workspace plan."""
    ws = await _create_workspace(
        db_session,
        slug="ws-webhook-activated",
        plan="free",
        razorpay_customer_id="cust_wh_001",
    )
    provider = _mock_provider()
    event = _make_webhook_event(event_type="subscription.activated")
    provider.verify_webhook = MagicMock(return_value=event)

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
        patch("app.services.billing_service.BillingService._is_event_processed", new=AsyncMock(return_value=False)),
        patch("app.services.billing_service.BillingService._mark_event_processed", new=AsyncMock()),
        patch("app.services.billing_service.BillingService._invalidate_workspace_cache", new=AsyncMock()),
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""

        service = BillingService(db_session)
        result = await service.process_webhook(
            provider_name="razorpay",
            payload={},
            raw_body=b"{}",
            signature="valid_sig",
        )

    assert result["status"] == "processed"
    assert result["action"] == "subscription_activated"
    assert result["event_type"] == "subscription.activated"

    # Workspace plan should be updated to "pro"
    ws_repo = WorkspaceRepository(db_session)
    updated_ws = await ws_repo.get_by_id(ws.id)
    assert updated_ws is not None
    assert updated_ws.plan == "pro"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_handle_webhook_invalid_signature_raises(db_session: AsyncSession) -> None:
    """process_webhook() re-raises ValueError when provider.verify_webhook raises."""
    provider = _mock_provider()
    provider.verify_webhook = MagicMock(side_effect=ValueError("Invalid Razorpay webhook signature"))

    with patch("app.services.billing_service.get_payment_provider", return_value=provider):
        service = BillingService(db_session)
        with pytest.raises(ValueError, match="Invalid Razorpay webhook signature"):
            await service.process_webhook(
                provider_name="razorpay",
                payload={},
                raw_body=b"tampered_body",
                signature="bad_sig",
            )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_handle_webhook_already_processed_skipped(db_session: AsyncSession) -> None:
    """process_webhook() returns skipped status when event was already processed."""
    provider = _mock_provider()
    event = _make_webhook_event(event_id="evt_dup")
    provider.verify_webhook = MagicMock(return_value=event)

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.BillingService._is_event_processed", new=AsyncMock(return_value=True)),
    ):
        service = BillingService(db_session)
        result = await service.process_webhook(
            provider_name="razorpay",
            payload={},
            raw_body=b"{}",
            signature="any_sig",
        )

    assert result["status"] == "skipped"
    assert result["reason"] == "Event already processed"
    assert result["event_id"] == "evt_dup"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_handle_webhook_subscription_cancelled(db_session: AsyncSession) -> None:
    """process_webhook() with subscription.cancelled downgrades workspace to free."""
    ws = await _create_workspace(db_session, slug="ws-wh-cancelled", plan="pro")

    sub_repo = SubscriptionRepository(db_session)
    await sub_repo.create(
        workspace_id=ws.id,
        provider="razorpay",
        provider_subscription_id="sub_wh_cancelled_002",
        provider_customer_id="cust_wh_cancelled_002",
        provider_plan_id="plan_pro_rzp",
        plan="pro",
        status="active",
    )
    await db_session.commit()

    provider = _mock_provider()
    event = _make_webhook_event(
        event_type="subscription.cancelled",
        event_id="evt_cancel_001",
        provider_subscription_id="sub_wh_cancelled_002",
        provider_customer_id="cust_wh_cancelled_002",
    )
    provider.verify_webhook = MagicMock(return_value=event)

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.settings") as mock_settings,
        patch("app.services.billing_service.BillingService._is_event_processed", new=AsyncMock(return_value=False)),
        patch("app.services.billing_service.BillingService._mark_event_processed", new=AsyncMock()),
        patch("app.services.billing_service.BillingService._invalidate_workspace_cache", new=AsyncMock()),
    ):
        mock_settings.default_payment_provider = "razorpay"
        mock_settings.razorpay_plan_id_pro = "plan_pro_rzp"
        mock_settings.razorpay_plan_id_business = "plan_biz_rzp"
        mock_settings.razorpay_plan_id_scale = "plan_scale_rzp"
        mock_settings.stripe_price_id_pro = ""
        mock_settings.stripe_price_id_business = ""

        service = BillingService(db_session)
        result = await service.process_webhook(
            provider_name="razorpay",
            payload={},
            raw_body=b"{}",
            signature="valid_sig",
        )

    assert result["status"] == "processed"
    assert result["action"] == "subscription_cancelled"
    assert result["plan"] == "free"

    ws_repo = WorkspaceRepository(db_session)
    updated_ws = await ws_repo.get_by_id(ws.id)
    assert updated_ws is not None
    assert updated_ws.plan == "free"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_handle_webhook_unhandled_event_type_ignored(db_session: AsyncSession) -> None:
    """process_webhook() returns ignored status for unknown event types."""
    provider = _mock_provider()
    event = _make_webhook_event(event_type="some.unknown.event", event_id="evt_unk")
    provider.verify_webhook = MagicMock(return_value=event)

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.BillingService._is_event_processed", new=AsyncMock(return_value=False)),
        patch("app.services.billing_service.BillingService._mark_event_processed", new=AsyncMock()),
    ):
        service = BillingService(db_session)
        result = await service.process_webhook(
            provider_name="razorpay",
            payload={},
            raw_body=b"{}",
            signature="any_sig",
        )

    assert result["status"] == "ignored"
    assert result["action"] == "unhandled_event"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_handle_webhook_payment_captured_processed(db_session: AsyncSession) -> None:
    """process_webhook() with payment.captured returns processed status."""
    provider = _mock_provider()
    event = _make_webhook_event(
        event_type="payment.captured",
        event_id="evt_pay_001",
        provider_subscription_id=None,
    )
    provider.verify_webhook = MagicMock(return_value=event)

    with (
        patch("app.services.billing_service.get_payment_provider", return_value=provider),
        patch("app.services.billing_service.BillingService._is_event_processed", new=AsyncMock(return_value=False)),
        patch("app.services.billing_service.BillingService._mark_event_processed", new=AsyncMock()),
    ):
        service = BillingService(db_session)
        result = await service.process_webhook(
            provider_name="razorpay",
            payload={},
            raw_body=b"{}",
            signature="any_sig",
        )

    assert result["status"] == "processed"
    assert result["action"] == "payment_captured"


# ---------------------------------------------------------------------------
# cancel_scheduled_downgrade tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_scheduled_downgrade_success(db_session: AsyncSession) -> None:
    """cancel_scheduled_downgrade() resumes a pending cancellation subscription."""
    ws = await _create_workspace(db_session, slug="ws-resume-sub", plan="pro")
    provider = _mock_provider()

    sub_repo = SubscriptionRepository(db_session)
    await sub_repo.create(
        workspace_id=ws.id,
        provider="razorpay",
        provider_subscription_id="sub_cancel_sched",
        provider_customer_id="cust_xyz",
        provider_plan_id="plan_pro_rzp",
        plan="pro",
        status="active",
        cancel_at_period_end=True,
    )
    await db_session.commit()

    with patch("app.services.billing_service.get_payment_provider", return_value=provider):
        service = BillingService(db_session)
        result = await service.cancel_scheduled_downgrade(workspace_id=ws.id)

    provider.resume_subscription.assert_awaited_once_with("sub_cancel_sched")
    assert result["status"] == "resumed"
    assert result["plan"] == "pro"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_scheduled_downgrade_no_pending_raises(db_session: AsyncSession) -> None:
    """cancel_scheduled_downgrade() raises ValueError when no scheduled downgrade exists."""
    ws = await _create_workspace(db_session, slug="ws-no-pending-cancel", plan="pro")

    service = BillingService(db_session)
    with pytest.raises(ValueError, match="No scheduled downgrade found"):
        await service.cancel_scheduled_downgrade(workspace_id=ws.id)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cancel_scheduled_downgrade_workspace_not_found(db_session: AsyncSession) -> None:
    """cancel_scheduled_downgrade() raises ValueError when workspace ID does not exist."""
    service = BillingService(db_session)
    with pytest.raises(ValueError, match="Workspace not found"):
        await service.cancel_scheduled_downgrade(workspace_id=888888)


# ---------------------------------------------------------------------------
# get_billing_info tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_billing_info_returns_correct_structure(db_session: AsyncSession) -> None:
    """get_billing_info() returns a dict with expected top-level keys."""
    ws = await _create_workspace(
        db_session,
        slug="ws-billing-info",
        plan="pro",
        razorpay_customer_id="cust_info_test",
    )

    service = BillingService(db_session)
    service.member_repo = MagicMock()
    service.member_repo.count_workspace_members = AsyncMock(return_value=2)

    result = await service.get_billing_info(workspace_id=ws.id)

    assert result["workspace_id"] == ws.id
    assert result["current_plan"] == "pro"
    assert result["razorpay_customer_id"] == "cust_info_test"
    assert "plan_limits" in result
    assert "subscription" in result
    assert "seats_used" in result


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_billing_info_workspace_not_found_raises(db_session: AsyncSession) -> None:
    """get_billing_info() raises ValueError for a non-existent workspace."""
    service = BillingService(db_session)
    with pytest.raises(ValueError, match="Workspace not found"):
        await service.get_billing_info(workspace_id=777777)


# ---------------------------------------------------------------------------
# schedule_downgrade edge-case: not-a-downgrade raises ValueError
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_schedule_downgrade_not_a_downgrade_raises(db_session: AsyncSession) -> None:
    """schedule_downgrade() raises ValueError when target plan is not lower than current."""
    ws = await _create_workspace(db_session, slug="ws-not-downgrade", plan="free")

    service = BillingService(db_session)
    with pytest.raises(ValueError, match="not a downgrade"):
        await service.schedule_downgrade(workspace_id=ws.id, target_plan="pro")
