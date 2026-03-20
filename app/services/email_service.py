"""Email service for sending emails."""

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
        """Send email via SendGrid API."""
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail

        message = Mail(
            from_email=(self.from_email, self.from_name),
            to_emails=to_email,
            subject=subject,
            html_content=html_body,
        )
        if text_body:
            message.plain_text_content = text_body

        sg = SendGridAPIClient(settings.sendgrid_api_key)
        response = sg.send(message)
        print(f"[EMAIL] SendGrid sent to {to_email}: {subject} (status={response.status_code})")

    async def _send_smtp(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str | None = None,
    ) -> None:
        """Send email via SMTP."""
        try:
            # Create message
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{self.from_name} <{self.from_email}>"
            msg["To"] = to_email

            # Add text and HTML parts
            if text_body:
                msg.attach(MIMEText(text_body, "plain"))
            msg.attach(MIMEText(html_body, "html"))

            # Connect and send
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
            # In production, you might want to queue for retry
            raise

    async def send_verification_email(
        self,
        to_email: str,
        name: str,
        verification_url: str,
    ) -> None:
        """
        Send email verification email.

        Args:
            to_email: Recipient email
            name: User name
            verification_url: Verification URL
        """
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

    async def send_password_reset_email(
        self,
        to_email: str,
        name: str,
        reset_url: str,
    ) -> None:
        """
        Send password reset email.

        Args:
            to_email: Recipient email
            name: User name
            reset_url: Password reset URL
        """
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
        """
        Send workspace invitation email.

        Args:
            to_email: Recipient email
            workspace_name: Workspace name
            invited_by_name: Name of user who sent invite
            invite_url: Invitation URL
        """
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

    async def send_welcome_email(
        self,
        to_email: str,
        name: str,
        workspace_name: str,
        dashboard_url: str = "https://app.preto.ai/dashboard",
        docs_url: str = "https://docs.preto.ai",
    ) -> None:
        """Send welcome email after successful registration."""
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

    async def send_contact_request_email(
        self,
        name: str,
        email: str,
        company: str,
        plan: str,
        message: str = "",
    ) -> None:
        """Send pricing inquiry notification to internal team."""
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
            subject=f"Pricing inquiry from {name} at {company} - {plan.title()} plan",
            html_body=html_body,
        )
