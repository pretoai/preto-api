"""Slack integration with Block Kit formatting."""

import time


def format_budget_alert(alert_event: dict) -> dict:
    """Format budget alert as Slack Block Kit message."""
    severity = alert_event.get("severity", "info")
    emoji = {"critical": ":rotating_light:", "warning": ":warning:", "info": ":information_source:"}.get(
        severity, ":bell:"
    )

    return {
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"{emoji} {alert_event.get('title', 'Alert')}"},
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": alert_event.get("message", "")},
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"*Severity:* {severity.upper()} | *Time:* <!date^{int(time.time())}^{{date_pretty}} at {{time}}|now>",
                    }
                ],
            },
        ]
    }


def format_spend_spike(alert_event: dict) -> dict:
    """Format spend spike alert."""
    event_data = alert_event.get("event_data", {})
    spike_pct = event_data.get("spike_percentage", 0)

    return {
        "blocks": [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f":chart_with_upwards_trend: Cost Spike: {spike_pct:.0f}% above average",
                },
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": alert_event.get("message", "")},
            },
            {
                "type": "section",
                "fields": [
                    {
                        "type": "mrkdwn",
                        "text": f"*Current Cost:* ${event_data.get('current_cost_cents', 0) / 100:.2f}",
                    },
                    {
                        "type": "mrkdwn",
                        "text": f"*Average Cost:* ${event_data.get('average_cost_cents', 0) / 100:.2f}",
                    },
                ],
            },
        ]
    }
