"""Async email sending task."""

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.email_task.send_email_task")
def send_email_task(
    to: str | list[str],
    subject: str,
    html_body: str,
    from_email: str | None = None,
) -> dict:
    """
    Send email asynchronously.

    Args:
        to: Recipient email address(es)
        subject: Email subject
        html_body: HTML email body
        from_email: Sender email (optional, uses default if not provided)

    Returns:
        Dict with send status
    """
    from app.config import settings

    # Normalize to list
    if isinstance(to, str):
        to = [to]

    # Use default from_email if not provided
    if not from_email:
        from_email = settings.email_from_address

    # TODO: Implement actual email sending
    # Options:
    # 1. SendGrid API
    # 2. AWS SES
    # 3. SMTP

    # For now, log the email
    print(f"📧 Email to {to}: {subject}")

    return {
        "to": to,
        "subject": subject,
        "status": "sent",
        "provider": "sendgrid",  # or ses, smtp
    }


@celery_app.task(name="app.workers.tasks.email_task.send_template_email_task")
def send_template_email_task(
    to: str | list[str],
    template_name: str,
    template_data: dict,
    subject: str | None = None,
) -> dict:
    """
    Send email using Jinja2 template.

    Args:
        to: Recipient email address(es)
        template_name: Template file name (e.g., 'verification.html')
        template_data: Data to pass to template
        subject: Email subject (optional, can be in template)

    Returns:
        Dict with send status
    """
    from jinja2 import Environment, FileSystemLoader

    # Load template
    template_dir = "/Users/gauravdagde/Projects/preto.ai/observe/preto-api/templates/emails"
    env = Environment(loader=FileSystemLoader(template_dir))
    template = env.get_template(template_name)

    # Render HTML
    html_body = template.render(**template_data)

    # Extract subject from template if not provided
    if not subject:
        # Simple extraction from first <title> tag
        import re

        title_match = re.search(r"<title>(.*?)</title>", html_body, re.DOTALL)
        subject = title_match.group(1).strip() if title_match else "Preto.ai Notification"

    # Send email
    return send_email_task(to, subject, html_body)
