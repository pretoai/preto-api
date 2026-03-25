"""Email service for sending emails via SendGrid."""

import asyncio
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import settings

# Setup Jinja2 environment for email templates
jinja_env = Environment(
    loader=FileSystemLoader("templates/emails"),
    autoescape=select_autoescape(["html", "xml"]),
)


class EmailService:
    """Service for sending emails."""

    def __init__(self):
        """Initialize email service."""
        self.from_email = settings.email_from_address
        self.from_name = settings.email_from_name

    async def send_email(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str | None = None,
    ) -> None:
        """
        Send email using configured provider.

        Args:
            to_email: Recipient email
            subject: Email subject
            html_body: HTML email body
            text_body: Optional plain text body
        """
        if settings.email_provider == "sendgrid":
            await self._send_sendgrid(to_email, subject, html_body, text_body)
        elif settings.email_provider == "smtp":
            await self._send_smtp(to_email, subject, html_body, text_body)
        else:
            print(f"[EMAIL] Would send to {to_email}: {subject}")

    async def _send_sendgrid(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str | None = None,
    ) -> None:
        """Send email via SendGrid."""
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Content, Email, Mail, To

        try:
            sg = SendGridAPIClient(settings.sendgrid_api_key)
            from_email = Email(self.from_email, self.from_name)
            to = To(to_email)
            content = Content("text/html", html_body)
            mail = Mail(from_email, to, subject, content)

            if text_body:
                mail.add_content(Content("text/plain", text_body))

            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(None, sg.send, mail)
            print(f"[EMAIL] Sent via SendGrid to {to_email}: {subject} (status={response.status_code})")

        except Exception as e:
            print(f"[EMAIL] SendGrid failed to send to {to_email}: {e}")
            raise

    async def _send_smtp(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str | None = None,
    ) -> None:
        """Send email via SMTP."""
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{self.from_name} <{self.from_email}>"
            msg["To"] = to_email

            if text_body:
                msg.attach(MIMEText(text_body, "plain"))
            msg.attach(MIMEText(html_body, "html"))

            if settings.smtp_ssl:
                smtp_class = smtplib.SMTP_SSL
            else:
                smtp_class = smtplib.SMTP

            with smtp_class(settings.smtp_host, settings.smtp_port) as server:
                if settings.smtp_tls and not settings.smtp_ssl:
                    server.starttls()

                if settings.smtp_username and settings.smtp_password:
                    server.login(settings.smtp_username, settings.smtp_password)

                server.send_message(msg)

            print(f"[EMAIL] Sent to {to_email}: {subject}")

        except Exception as e:
            print(f"[EMAIL] Failed to send to {to_email}: {e}")
            raise

    # ------------------------------------------------------------------
    # Transactional emails
    # ------------------------------------------------------------------

    async def send_verification_email(
        self,
        to_email: str,
        name: str,
        verification_url: str,
    ) -> None:
        """Send email verification email."""
        template = jinja_env.get_template("verification.html")
        html_body = template.render(
            name=name,
            verification_url=verification_url,
        )

        await self.send_email(
            to_email=to_email,
            subject="Verify your email - Preto.ai",
            html_body=html_body,
        )

    async def send_welcome_email(
        self,
        to_email: str,
        name: str,
        workspace_name: str,
        dashboard_url: str = "https://app.preto.ai/dashboard",
        docs_url: str = "https://app.preto.ai/docs",
    ) -> None:
        """Send welcome email after successful registration.

        Args:
            to_email: Recipient email.
            name: User's name.
            workspace_name: Name of the auto-created workspace.
            dashboard_url: URL to the dashboard.
            docs_url: URL to the documentation.
        """
        template = jinja_env.get_template("welcome.html")
        html_body = template.render(
            name=name,
            workspace_name=workspace_name,
            dashboard_url=dashboard_url,
            docs_url=docs_url,
        )

        await self.send_email(
            to_email=to_email,
            subject=f"Welcome to Preto.ai, {name}!",
            html_body=html_body,
        )

    async def send_password_reset_email(
        self,
        to_email: str,
        name: str,
        reset_url: str,
    ) -> None:
        """Send password reset email."""
        template = jinja_env.get_template("password_reset.html")
        html_body = template.render(
            name=name,
            reset_url=reset_url,
        )

        await self.send_email(
            to_email=to_email,
            subject="Reset your password - Preto.ai",
            html_body=html_body,
        )

    async def send_invite_email(
        self,
        to_email: str,
        workspace_name: str,
        invited_by_name: str,
        invite_url: str,
    ) -> None:
        """Send workspace invitation email."""
        template = jinja_env.get_template("invite.html")
        html_body = template.render(
            workspace_name=workspace_name,
            invited_by_name=invited_by_name,
            invite_url=invite_url,
        )

        await self.send_email(
            to_email=to_email,
            subject=f"You've been invited to {workspace_name} - Preto.ai",
            html_body=html_body,
        )

    async def send_contact_request_email(
        self,
        name: str,
        email: str,
        company: str,
        plan: str,
        message: str,
    ) -> None:
        """Send internal contact request email to the sales team.

        Triggered when a non-India user requests pricing info.

        Args:
            name: Requester's name.
            email: Requester's email.
            company: Company name.
            plan: Plan tier they're interested in.
            message: Additional message from the requester.
        """
        template = jinja_env.get_template("contact_request.html")
        html_body = template.render(
            name=name,
            email=email,
            company=company,
            plan=plan,
            message=message,
        )

        await self.send_email(
            to_email="gaurav@preto.ai",
            subject=f"[Preto.ai] New pricing inquiry from {name} ({company}) - {plan} plan",
            html_body=html_body,
        )
