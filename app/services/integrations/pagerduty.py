"""PagerDuty integration via Events API v2."""

import httpx


PAGERDUTY_EVENTS_URL = "https://events.pagerduty.com/v2/enqueue"


async def trigger_incident(routing_key: str, alert_event: dict, dedup_key: str | None = None) -> dict:
    """Trigger a PagerDuty incident."""
    severity_map = {"critical": "critical", "warning": "warning", "info": "info"}

    payload = {
        "routing_key": routing_key,
        "event_action": "trigger",
        "dedup_key": dedup_key
        or f"preto-{alert_event.get('type', 'unknown')}-{alert_event.get('workspace_id', '')}",
        "payload": {
            "summary": alert_event.get("title", "Preto Alert"),
            "severity": severity_map.get(alert_event.get("severity", "info"), "info"),
            "source": "preto.ai",
            "custom_details": alert_event.get("event_data", {}),
        },
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(PAGERDUTY_EVENTS_URL, json=payload)
        return {"status_code": response.status_code, "body": response.json()}


async def resolve_incident(routing_key: str, dedup_key: str) -> dict:
    """Resolve a PagerDuty incident."""
    payload = {
        "routing_key": routing_key,
        "event_action": "resolve",
        "dedup_key": dedup_key,
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(PAGERDUTY_EVENTS_URL, json=payload)
        return {"status_code": response.status_code, "body": response.json()}
