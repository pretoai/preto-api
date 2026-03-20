"""Notification dispatcher service for alert events.

Dispatches alert events to configured channels: email, Slack, and webhook.
Includes deduplication via Redis to prevent alert spam.
"""

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime

import httpx

from app.core.redis import cache_key_exists, set_cache
from app.services.email_service import EmailService

logger = logging.getLogger(__name__)

# Severity emoji mapping for Slack Block Kit
SEVERITY_EMOJI = {
    "critical": ":red_circle:",
    "warning": ":large_orange_circle:",
    "info": ":large_blue_circle:",
}

# Retry configuration
MAX_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 1.0
WEBHOOK_TIMEOUT_SECONDS = 10.0


class NotificationDispatcher:
    """Dispatches alert events to configured notification channels."""

    def __init__(self) -> None:
        """Initialize with EmailService."""
        self.email_service = EmailService()

    async def send_slack(self, webhook_url: str, alert_event: dict) -> bool:
        """
        POST Block Kit payload to Slack webhook URL.

        Uses 3 retries with exponential backoff.

        Args:
            webhook_url: Slack incoming webhook URL
            alert_event: Alert event data dict

        Returns:
            True if message was sent successfully
        """
        severity = alert_event.get("severity", "info")
        emoji = SEVERITY_EMOJI.get(severity, ":large_blue_circle:")
        title = alert_event.get("title", "Preto.ai Alert")
        message = alert_event.get("message", "An alert was triggered.")
        timestamp = alert_event.get("triggered_at", datetime.now(UTC).isoformat())

        payload = {
            "blocks": [
                {
                    "type": "header",
                    "text": {
                        "type": "plain_text",
                        "text": title,
                        "emoji": True,
                    },
                },
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"{emoji} *{severity.upper()}*\n{message}",
                    },
                },
                {
                    "type": "context",
                    "elements": [
                        {
                            "type": "mrkdwn",
                            "text": f"Triggered at {timestamp}",
                        }
                    ],
                },
            ]
        }

        backoff = INITIAL_BACKOFF_SECONDS
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        webhook_url,
                        json=payload,
                        timeout=WEBHOOK_TIMEOUT_SECONDS,
                    )
                    if response.status_code == 200:
                        logger.info("Slack notification sent successfully")
                        return True
                    logger.warning(
                        "Slack webhook returned %d on attempt %d/%d",
                        response.status_code,
                        attempt,
                        MAX_RETRIES,
                    )
            except (httpx.HTTPError, httpx.TimeoutException) as e:
                logger.warning(
                    "Slack webhook error on attempt %d/%d: %s",
                    attempt,
                    MAX_RETRIES,
                    str(e),
                )

            if attempt < MAX_RETRIES:
                import asyncio

                await asyncio.sleep(backoff)
                backoff *= 2

        logger.error("Slack notification failed after %d retries", MAX_RETRIES)
        return False

    async def send_webhook(self, url: str, secret: str, payload: dict) -> bool:
        """
        POST payload to webhook URL with HMAC-SHA256 signature.

        Uses 3 retries with exponential backoff. Timeout 10s.

        Args:
            url: Webhook endpoint URL
            secret: Shared secret for HMAC signing
            payload: JSON payload to send

        Returns:
            True if webhook was delivered successfully
        """
        body = json.dumps(payload)
        signature = hmac.new(
            secret.encode(),
            body.encode(),
            hashlib.sha256,
        ).hexdigest()

        headers = {
            "Content-Type": "application/json",
            "X-Preto-Signature": signature,
        }

        backoff = INITIAL_BACKOFF_SECONDS
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        url,
                        content=body,
                        headers=headers,
                        timeout=WEBHOOK_TIMEOUT_SECONDS,
                    )
                    if 200 <= response.status_code < 300:
                        logger.info("Webhook notification sent successfully to %s", url)
                        return True
                    logger.warning(
                        "Webhook returned %d on attempt %d/%d",
                        response.status_code,
                        attempt,
                        MAX_RETRIES,
                    )
            except httpx.TimeoutException:
                logger.warning(
                    "Webhook timeout on attempt %d/%d for %s",
                    attempt,
                    MAX_RETRIES,
                    url,
                )
            except httpx.HTTPError as e:
                logger.warning(
                    "Webhook error on attempt %d/%d: %s",
                    attempt,
                    MAX_RETRIES,
                    str(e),
                )

            if attempt < MAX_RETRIES:
                import asyncio

                await asyncio.sleep(backoff)
                backoff *= 2

        logger.error("Webhook notification failed after %d retries to %s", MAX_RETRIES, url)
        return False

    async def send_email(self, recipients: list[str], alert_event: dict) -> bool:
        """
        Send formatted alert email to recipients.

        Args:
            recipients: List of email addresses
            alert_event: Alert event data dict

        Returns:
            True if all emails were sent successfully
        """
        severity = alert_event.get("severity", "info")
        title = alert_event.get("title", "Preto.ai Alert")
        message = alert_event.get("message", "An alert was triggered.")
        timestamp = alert_event.get("triggered_at", datetime.now(UTC).isoformat())

        subject = f"[{severity.upper()}] {title} - Preto.ai"
        html_body = f"""
        <div style="font-family: sans-serif; max-width: 600px; margin: 0 auto;">
            <h2 style="color: #1a1a1a;">{title}</h2>
            <div style="padding: 16px; background-color: #f5f5f5; border-radius: 8px; margin: 16px 0;">
                <p style="margin: 0 0 8px 0;"><strong>Severity:</strong> {severity.upper()}</p>
                <p style="margin: 0 0 8px 0;">{message}</p>
                <p style="margin: 0; color: #666; font-size: 12px;">Triggered at {timestamp}</p>
            </div>
            <p style="color: #888; font-size: 12px;">
                This alert was sent by Preto.ai Observe.
                Manage your alert settings in the dashboard.
            </p>
        </div>
        """

        all_sent = True
        for recipient in recipients:
            try:
                await self.email_service.send_email(
                    to_email=recipient,
                    subject=subject,
                    html_body=html_body,
                )
            except Exception as e:
                logger.error("Failed to send alert email to %s: %s", recipient, str(e))
                all_sent = False

        return all_sent

    async def dispatch(self, alert_rule, alert_event: dict) -> dict:
        """
        Fan-out alert event to all configured channels on the alert rule.

        Deduplicates using Redis with a key based on rule ID and event type,
        with TTL equal to the rule's cooldown_minutes.

        Args:
            alert_rule: AlertRule model instance
            alert_event: Alert event data dict

        Returns:
            Dict with channel results, e.g. {"email": True, "slack": False, "webhook": True}
        """
        event_type = alert_event.get("type", "unknown")
        dedup_key = f"alert_dedup:{alert_rule.id}:{event_type}"

        # Check deduplication
        if await cache_key_exists(dedup_key):
            logger.info(
                "Alert dedup: skipping rule %d event %s (within cooldown)",
                alert_rule.id,
                event_type,
            )
            return {"deduplicated": True}

        # Set dedup key with cooldown TTL
        cooldown_seconds = (alert_rule.cooldown_minutes or 60) * 60
        await set_cache(dedup_key, "1", ttl=cooldown_seconds)

        channels = alert_rule.channels or []
        results: dict[str, bool] = {}

        # Fan-out to all configured channels
        if "email" in channels and alert_rule.email_recipients:
            results["email"] = await self.send_email(
                recipients=alert_rule.email_recipients,
                alert_event=alert_event,
            )

        if "slack" in channels and alert_rule.slack_webhook_url:
            results["slack"] = await self.send_slack(
                webhook_url=alert_rule.slack_webhook_url,
                alert_event=alert_event,
            )

        if "webhook" in channels and alert_rule.webhook_url:
            # Use a default secret if none configured; in production this
            # should come from the alert rule or workspace settings.
            webhook_secret = getattr(alert_rule, "webhook_secret", "") or ""
            results["webhook"] = await self.send_webhook(
                url=alert_rule.webhook_url,
                secret=webhook_secret,
                payload=alert_event,
            )

        logger.info(
            "Dispatched alert rule %d to channels: %s",
            alert_rule.id,
            results,
        )
        return results
