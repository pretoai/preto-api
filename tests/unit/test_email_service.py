"""Unit tests for EmailService.

Tests SendGrid and SMTP sending paths, welcome email, contact request email,
and template rendering. No real emails are sent.
"""

from unittest.mock import AsyncMock, patch

import pytest

from app.services.email_service import EmailService

# ---------------------------------------------------------------------------
# Routing: SendGrid vs SMTP
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_email_routes_to_sendgrid_dynamic() -> None:
    """TC-EMAIL-U-001: When _use_sendgrid returns True, _send_sendgrid_dynamic is used."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=True), \
         patch.object(service, "_send_sendgrid_dynamic", new_callable=AsyncMock) as mock_sg:
        await service.send_verification_email(
            to_email="user@test.com",
            name="Test",
            verification_url="https://example.com/verify",
        )
    mock_sg.assert_awaited_once()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_email_routes_to_smtp() -> None:
    """TC-EMAIL-U-002: When _use_sendgrid returns False, _send_smtp is used."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        await service.send_verification_email(
            to_email="user@test.com",
            name="Test",
            verification_url="https://example.com/verify",
        )
    mock_smtp.assert_awaited_once()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_email_smtp_path_does_not_raise() -> None:
    """TC-EMAIL-U-003: SMTP path completes without raising when smtp is patched."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock):
        await service.send_verification_email(
            to_email="user@test.com",
            name="Test",
            verification_url="https://example.com/verify",
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_sendgrid_dynamic_is_callable() -> None:
    """TC-EMAIL-U-004: _send_sendgrid_dynamic method exists and is awaitable."""
    service = EmailService()
    assert callable(service._send_sendgrid_dynamic)


# ---------------------------------------------------------------------------
# Welcome email
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_welcome_email_calls_smtp_with_name() -> None:
    """TC-EMAIL-U-005: send_welcome_email() renders name into subject and body."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        await service.send_welcome_email(
            to_email="alice@example.com",
            name="Alice",
            workspace_name="Alices Workspace",
        )

    mock_smtp.assert_awaited_once()
    _, subject, html = mock_smtp.call_args.args
    assert "Alice" in subject
    assert "Alice" in html
    assert "Alices Workspace" in html


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_welcome_email_includes_dashboard_url() -> None:
    """TC-EMAIL-U-006: Welcome email HTML includes the dashboard URL."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        await service.send_welcome_email(
            to_email="bob@example.com",
            name="Bob",
            workspace_name="Bob Co",
            dashboard_url="https://app.preto.ai/dashboard",
        )

    _, _, html = mock_smtp.call_args.args
    assert "https://app.preto.ai/dashboard" in html


# ---------------------------------------------------------------------------
# Contact request email
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_contact_request_email_sends_to_gaurav() -> None:
    """TC-EMAIL-U-007: send_contact_request_email() sends to gaurav@preto.ai."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        await service.send_contact_request_email(
            name="John Doe",
            email="john@acme.com",
            company="Acme Corp",
            plan="business",
            message="We need custom invoicing.",
        )

    mock_smtp.assert_awaited_once()
    to_email, subject, _ = mock_smtp.call_args.args
    assert to_email == "gaurav@preto.ai"
    assert "John Doe" in subject
    assert "Acme Corp" in subject
    assert "business" in subject.lower()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_contact_request_email_includes_details_in_body() -> None:
    """TC-EMAIL-U-008: Contact request email body includes all submitted details."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        await service.send_contact_request_email(
            name="Jane Smith",
            email="jane@startup.io",
            company="Startup Inc",
            plan="pro",
            message="Interested in annual billing.",
        )

    _, _, html = mock_smtp.call_args.args
    assert "Jane Smith" in html
    assert "jane@startup.io" in html
    assert "Startup Inc" in html
    assert "Interested in annual billing." in html


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_contact_request_email_empty_message() -> None:
    """TC-EMAIL-U-009: Contact request email works with empty message."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        await service.send_contact_request_email(
            name="Test User",
            email="test@example.com",
            company="Test Co",
            plan="scale",
            message="",
        )

    mock_smtp.assert_awaited_once()


# ---------------------------------------------------------------------------
# Verification email
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_send_verification_email_renders_url() -> None:
    """TC-EMAIL-U-010: Verification email includes the verification URL."""
    service = EmailService()
    with patch.object(service, "_use_sendgrid", return_value=False), \
         patch.object(service, "_send_smtp", new_callable=AsyncMock) as mock_smtp:
        await service.send_verification_email(
            to_email="user@test.com",
            name="Test User",
            verification_url="https://app.preto.ai/verify?token=abc123",
        )

    _, subject, html = mock_smtp.call_args.args
    assert "https://app.preto.ai/verify?token=abc123" in html
    assert "Verify" in subject
