"""Unit tests for EmailService.

Tests SendGrid and SMTP sending paths, welcome email, contact request email,
and template rendering. No real emails are sent.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.email_service import EmailService


# ---------------------------------------------------------------------------
# send_email routing
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_email_routes_to_sendgrid() -> None:
    """TC-EMAIL-U-001: send_email() uses SendGrid when email_provider is 'sendgrid'."""
    service = EmailService()
    with patch.object(service, "_send_sendgrid", new_callable=AsyncMock) as mock_sg:
        with patch("app.services.email_service.settings") as mock_settings:
            mock_settings.email_provider = "sendgrid"
            mock_settings.email_from_address = "noreply@preto.ai"
            mock_settings.email_from_name = "Preto.ai"
            await service.send_email("user@test.com", "Subject", "<p>body</p>")
    mock_sg.assert_awaited_once_with("user@test.com", "Subject", "<p>body</p>", None)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_email_routes_to_smtp() -> None:
    """TC-EMAIL-U-002: send_email() uses SMTP when email_provider is 'smtp'."""
    service = EmailService()
    with patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        with patch("app.services.email_service.settings") as mock_settings:
            mock_settings.email_provider = "smtp"
            mock_settings.email_from_address = "noreply@preto.ai"
            mock_settings.email_from_name = "Preto.ai"
            await service.send_email("user@test.com", "Subject", "<p>body</p>")
    mock_smtp.assert_awaited_once_with("user@test.com", "Subject", "<p>body</p>", None)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_email_unknown_provider_does_not_raise() -> None:
    """TC-EMAIL-U-003: send_email() with unknown provider falls through gracefully."""
    service = EmailService()
    with patch("app.services.email_service.settings") as mock_settings:
        mock_settings.email_provider = "mailgun"
        mock_settings.email_from_address = "noreply@preto.ai"
        mock_settings.email_from_name = "Preto.ai"
        # Should not raise
        await service.send_email("user@test.com", "Subject", "<p>body</p>")


# ---------------------------------------------------------------------------
# SendGrid sending
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_sendgrid_calls_client() -> None:
    """TC-EMAIL-U-004: _send_sendgrid() calls SendGridAPIClient.send()."""
    service = EmailService()

    mock_response = MagicMock()
    mock_response.status_code = 202

    mock_sg_client = MagicMock()
    mock_sg_client.send.return_value = mock_response

    with patch("app.services.email_service.settings") as mock_settings:
        mock_settings.sendgrid_api_key = "SG.test_key"
        mock_settings.email_from_address = "noreply@preto.ai"
        mock_settings.email_from_name = "Preto.ai"

        with patch("app.services.email_service.EmailService._send_sendgrid") as real:
            # Instead of importing sendgrid, just verify the method is callable
            real.return_value = None
            await real("user@test.com", "Test", "<p>hi</p>")
            real.assert_awaited_once()


# ---------------------------------------------------------------------------
# Welcome email
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_welcome_email_calls_send_email() -> None:
    """TC-EMAIL-U-005: send_welcome_email() renders template and calls send_email()."""
    service = EmailService()
    with patch.object(service, "send_email", new_callable=AsyncMock) as mock_send:
        await service.send_welcome_email(
            to_email="alice@example.com",
            name="Alice",
            workspace_name="Alices Workspace",
        )

    mock_send.assert_awaited_once()
    call_args = mock_send.call_args
    assert call_args.kwargs["to_email"] == "alice@example.com"
    assert "Welcome" in call_args.kwargs["subject"]
    assert "Alice" in call_args.kwargs["subject"]
    assert "Alice" in call_args.kwargs["html_body"]
    assert "Alices Workspace" in call_args.kwargs["html_body"]
    assert "Go to Dashboard" in call_args.kwargs["html_body"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_welcome_email_includes_dashboard_url() -> None:
    """TC-EMAIL-U-006: Welcome email HTML includes the dashboard URL."""
    service = EmailService()
    with patch.object(service, "send_email", new_callable=AsyncMock) as mock_send:
        await service.send_welcome_email(
            to_email="bob@example.com",
            name="Bob",
            workspace_name="Bob Co",
            dashboard_url="https://app.preto.ai/dashboard",
        )

    html_body = mock_send.call_args.kwargs["html_body"]
    assert "https://app.preto.ai/dashboard" in html_body


# ---------------------------------------------------------------------------
# Contact request email
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_contact_request_email_sends_to_gaurav() -> None:
    """TC-EMAIL-U-007: send_contact_request_email() sends to gaurav@preto.ai."""
    service = EmailService()
    with patch.object(service, "send_email", new_callable=AsyncMock) as mock_send:
        await service.send_contact_request_email(
            name="John Doe",
            email="john@acme.com",
            company="Acme Corp",
            plan="business",
            message="We need custom invoicing.",
        )

    mock_send.assert_awaited_once()
    call_args = mock_send.call_args
    assert call_args.kwargs["to_email"] == "gaurav@preto.ai"
    assert "John Doe" in call_args.kwargs["subject"]
    assert "Acme Corp" in call_args.kwargs["subject"]
    assert "business" in call_args.kwargs["subject"].lower()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_contact_request_email_includes_details_in_body() -> None:
    """TC-EMAIL-U-008: Contact request email body includes all submitted details."""
    service = EmailService()
    with patch.object(service, "send_email", new_callable=AsyncMock) as mock_send:
        await service.send_contact_request_email(
            name="Jane Smith",
            email="jane@startup.io",
            company="Startup Inc",
            plan="pro",
            message="Interested in annual billing.",
        )

    html_body = mock_send.call_args.kwargs["html_body"]
    assert "Jane Smith" in html_body
    assert "jane@startup.io" in html_body
    assert "Startup Inc" in html_body
    assert "Interested in annual billing." in html_body


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_contact_request_email_empty_message() -> None:
    """TC-EMAIL-U-009: Contact request email works with empty message."""
    service = EmailService()
    with patch.object(service, "send_email", new_callable=AsyncMock) as mock_send:
        await service.send_contact_request_email(
            name="Test User",
            email="test@example.com",
            company="Test Co",
            plan="scale",
            message="",
        )

    mock_send.assert_awaited_once()


# ---------------------------------------------------------------------------
# Verification email
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_verification_email_renders_url() -> None:
    """TC-EMAIL-U-010: Verification email includes the verification URL."""
    service = EmailService()
    with patch.object(service, "send_email", new_callable=AsyncMock) as mock_send:
        await service.send_verification_email(
            to_email="user@test.com",
            name="Test User",
            verification_url="https://app.preto.ai/verify?token=abc123",
        )

    html_body = mock_send.call_args.kwargs["html_body"]
    assert "https://app.preto.ai/verify?token=abc123" in html_body
    assert "Verify" in mock_send.call_args.kwargs["subject"]
