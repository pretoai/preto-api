"""Webhook delivery service with HMAC signing and retries."""

import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime

import httpx

from app.core.clickhouse import get_clickhouse_client


class WebhookDeliveryService:
    """Delivers webhook events with HMAC signing and retry logic."""

    async def deliver(self, url: str, secret: str, event_type: str, payload: dict) -> dict:
        """Deliver a webhook with HMAC-SHA256 signature and up to 3 retries."""
        body = json.dumps(payload, default=str)
        signature = hmac.new(
            secret.encode(), body.encode(), hashlib.sha256
        ).hexdigest()

        headers = {
            "Content-Type": "application/json",
            "X-Preto-Signature": signature,
            "X-Preto-Event": event_type,
            "X-Preto-Timestamp": datetime.now(UTC).isoformat(),
        }

        last_error = None
        attempts = 0
        status_code = 0

        async with httpx.AsyncClient(timeout=10.0) as client:
            for attempt in range(3):
                attempts = attempt + 1
                try:
                    response = await client.post(url, content=body, headers=headers)
                    status_code = response.status_code

                    if response.status_code < 400:
                        await self._log_delivery(url, event_type, status_code, attempts, True)
                        return {"success": True, "status_code": status_code, "attempts": attempts}

                    # Don't retry client errors (4xx)
                    if 400 <= response.status_code < 500:
                        await self._log_delivery(url, event_type, status_code, attempts, False)
                        return {"success": False, "status_code": status_code, "attempts": attempts}

                    last_error = f"HTTP {response.status_code}"
                except httpx.TimeoutException:
                    last_error = "timeout"
                except Exception as e:
                    last_error = str(e)

                # Exponential backoff
                if attempt < 2:
                    await asyncio.sleep(2**attempt)

        await self._log_delivery(url, event_type, status_code, attempts, False, last_error)
        return {"success": False, "error": last_error, "attempts": attempts}

    async def _log_delivery(self, url, event_type, status_code, attempts, success, error=None):
        """Log delivery attempt to ClickHouse."""
        try:
            ch_client = get_clickhouse_client()
            ch_client.insert(
                "webhook_delivery_log",
                [[url, event_type, status_code, attempts, success, error or "", datetime.now(UTC)]],
                column_names=["url", "event_type", "status_code", "attempts", "success", "error", "timestamp"],
            )
        except Exception:
            pass  # Non-critical
