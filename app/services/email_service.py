"""Email service for sending emails via SendGrid Dynamic Templates or SMTP."""

import asyncio
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from app.config import settings

_TEMPLATE_DIR = Path(__file__).parent.parent.parent / "templates" / "emails"


class EmailService:
    """Service for sending transactional emails.

    For SendGrid (production): uses Dynamic Templates — template HTML lives in the
    SendGrid dashboard, code only sends template_id + dynamic data.

    For SMTP (local/dev): generates simple inline HTML directly, no template files needed.
    """

    def __init__(self):
        self.from_email = settings.email_from_address
        self.from_name = settings.email_from_name

    # ------------------------------------------------------------------
    # Internal send helpers
    # ------------------------------------------------------------------

    async def _send_sendgrid_dynamic(
        self,
        to_email: str,
        template_id: str,
        dynamic_data: dict,
    ) -> bool:
        """Send via SendGrid Dynamic Template API. Returns True on success, False on failure."""
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Email, Mail, To

        try:
            mail = Mail()
            mail.from_email = Email(self.from_email, self.from_name)
            mail.to = [To(to_email)]
            mail.template_id = template_id
            mail.dynamic_template_data = dynamic_data

            sg = SendGridAPIClient(settings.sendgrid_api_key)
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(None, sg.send, mail)
            print(
                f"[EMAIL] Sent dynamic template {template_id} to {to_email} "
                f"(status={response.status_code})"
            )
            return True
        except Exception as e:
            print(f"[EMAIL] SendGrid failed for {to_email}: {e} — falling back to SMTP")
            return False

    async def _send_smtp(
        self,
        to_email: str,
        subject: str,
        html_body: str,
    ) -> None:
        """Send via SMTP (used for local/dev or when SendGrid template IDs aren't set)."""
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{self.from_name} <{self.from_email}>"
            msg["To"] = to_email
            msg.attach(MIMEText(html_body, "html"))

            smtp_class = smtplib.SMTP_SSL if settings.smtp_ssl else smtplib.SMTP
            with smtp_class(settings.smtp_host, settings.smtp_port) as server:
                if settings.smtp_tls and not settings.smtp_ssl:
                    server.starttls()
                if settings.smtp_username and settings.smtp_password:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)

            print(f"[EMAIL] Sent via SMTP to {to_email}: {subject}")
        except Exception as e:
            print(f"[EMAIL] SMTP send failed to {to_email}: {e}")
            raise

    def _use_sendgrid(self, template_id: str) -> bool:
        """Return True if we should use SendGrid dynamic templates."""
        return (
            settings.email_provider == "sendgrid"
            and bool(settings.sendgrid_api_key)
            and bool(template_id)
        )

    # ------------------------------------------------------------------
    # Transactional emails
    # ------------------------------------------------------------------

    async def send_verification_email(
        self,
        to_email: str,
        name: str,
        verification_url: str,
    ) -> None:
        """Send email verification link."""
        template_id = settings.sendgrid_template_verification
        if self._use_sendgrid(template_id):
            sent = await self._send_sendgrid_dynamic(
                to_email=to_email,
                template_id=template_id,
                dynamic_data={"name": name, "verification_url": verification_url},
            )
            if sent:
                return
        html = (
            f"<p>Hi {name},</p>"
            f"<p>Please verify your email: "
            f'<a href="{verification_url}">{verification_url}</a></p>'
            f"<p>The Preto.ai team</p>"
        )
        await self._send_smtp(to_email, "Verify your email - Preto.ai", html)

    async def send_welcome_email(
        self,
        to_email: str,
        name: str,
        workspace_name: str,
        dashboard_url: str = "https://app.preto.ai/dashboard",
        docs_url: str = "https://app.preto.ai/docs",
    ) -> None:
        """Send welcome email after successful registration."""
        template_id = settings.sendgrid_template_welcome
        if self._use_sendgrid(template_id):
            sent = await self._send_sendgrid_dynamic(
                to_email=to_email,
                template_id=template_id,
                dynamic_data={
                    "name": name,
                    "workspace_name": workspace_name,
                    "dashboard_url": dashboard_url,
                    "docs_url": docs_url,
                },
            )
            if sent:
                return
        html = (
            f"<p>Hi {name}, welcome to Preto.ai!</p>"
            f"<p>Your workspace <strong>{workspace_name}</strong> is ready.</p>"
            f'<p><a href="{dashboard_url}">Open dashboard</a> | '
            f'<a href="{docs_url}">Read docs</a></p>'
        )
        await self._send_smtp(to_email, f"Welcome to Preto.ai, {name}!", html)

    async def send_password_reset_email(
        self,
        to_email: str,
        name: str,
        reset_url: str,
    ) -> None:
        """Send password reset link."""
        template_id = settings.sendgrid_template_password_reset
        if self._use_sendgrid(template_id):
            sent = await self._send_sendgrid_dynamic(
                to_email=to_email,
                template_id=template_id,
                dynamic_data={"name": name, "reset_url": reset_url},
            )
            if sent:
                return
        html = (
            f"<p>Hi {name},</p>"
            f'<p>Reset your password: <a href="{reset_url}">{reset_url}</a></p>'
            f"<p>If you didn't request this, ignore this email.</p>"
        )
        await self._send_smtp(to_email, "Reset your password - Preto.ai", html)

    async def send_invite_email(
        self,
        to_email: str,
        workspace_name: str,
        invited_by_name: str,
        invite_url: str,
    ) -> None:
        """Send workspace invitation."""
        template_id = settings.sendgrid_template_invite
        if self._use_sendgrid(template_id):
            sent = await self._send_sendgrid_dynamic(
                to_email=to_email,
                template_id=template_id,
                dynamic_data={
                    "workspace_name": workspace_name,
                    "invited_by_name": invited_by_name,
                    "invite_url": invite_url,
                },
            )
            if sent:
                return
        html = (
            f"<p>{invited_by_name} has invited you to join "
            f"<strong>{workspace_name}</strong> on Preto.ai.</p>"
            f'<p><a href="{invite_url}">Accept invitation</a></p>'
        )
        await self._send_smtp(
            to_email, f"You've been invited to {workspace_name} - Preto.ai", html
        )

    async def send_contact_request_email(
        self,
        name: str,
        email: str,
        company: str,
        plan: str,
        message: str,
    ) -> None:
        """Send internal contact/pricing inquiry to the sales team."""
        template_id = settings.sendgrid_template_contact_request
        if self._use_sendgrid(template_id):
            await self._send_sendgrid_dynamic(
                to_email="gaurav@preto.ai",
                template_id=template_id,
                dynamic_data={
                    "name": name,
                    "email": email,
                    "company": company,
                    "plan": plan,
                    "message": message,
                },
            )
        else:
            html = (
                f"<p><strong>Name:</strong> {name}<br>"
                f"<strong>Email:</strong> {email}<br>"
                f"<strong>Company:</strong> {company}<br>"
                f"<strong>Plan:</strong> {plan}</p>"
                f"<p>{message}</p>"
            )
            await self._send_smtp(
                "gaurav@preto.ai",
                f"[Preto.ai] New pricing inquiry from {name} ({company}) - {plan} plan",
                html,
            )

    async def send_email(
        self,
        to_email: str,
        subject: str,
        html_body: str,
    ) -> None:
        """Send a generic transactional email via SMTP (used by alert dispatcher)."""
        await self._send_smtp(to_email, subject, html_body)

    # ------------------------------------------------------------------
    # Digest emails (Jinja2 templates, always SMTP — no SendGrid template IDs)
    # ------------------------------------------------------------------

    def _render_template(self, template_name: str, **kwargs: object) -> str:
        """Render a Jinja2 email template from the templates/emails directory."""
        from jinja2 import Environment, FileSystemLoader

        env = Environment(loader=FileSystemLoader(str(_TEMPLATE_DIR)))

        # Add a simple token formatter filter
        def _fmt_tokens(n: int) -> str:
            if n >= 1_000_000:
                return f"{n / 1_000_000:.2f}M"
            if n >= 1_000:
                return f"{n / 1_000:.0f}K"
            return str(n)

        env.filters["format_tokens"] = _fmt_tokens
        return env.get_template(template_name).render(**kwargs)

    async def send_weekly_digest_email(
        self,
        to_email: str,
        user_name: str,
        template_data: dict,
    ) -> None:
        """Render weekly_digest.html and send via SMTP."""
        html = self._render_template(
            "weekly_digest.html",
            user_name=user_name,
            **template_data,
        )
        session_count = template_data.get("session_count", 0)
        subject = f"Your AI week: {session_count} session{'s' if session_count != 1 else ''}"
        await self._send_smtp(to_email, subject, html)

    async def send_daily_digest_email(
        self,
        to_email: str,
        user_name: str,
        template_data: dict,
    ) -> None:
        """Render daily_digest.html and send via SMTP."""
        html = self._render_template(
            "daily_digest.html",
            user_name=user_name,
            **template_data,
        )
        sessions = template_data.get("sessions", 0)
        date_label = template_data.get("date_label", "Yesterday")
        subject = f"Yesterday: {sessions} session{'s' if sessions != 1 else ''} — {date_label}"
        await self._send_smtp(to_email, subject, html)

    async def send_billing_alert_email(
        self,
        to_email: str,
        user_name: str,
        template_data: dict,
    ) -> None:
        """Render billing_alert.html and send via SMTP."""
        html = self._render_template(
            "billing_alert.html",
            user_name=user_name,
            **template_data,
        )
        await self._send_smtp(
            to_email,
            "⚠️ Preto: You may be paying double for Claude Code",
            html,
        )
