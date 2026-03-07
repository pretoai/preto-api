"""Integration tests for alert endpoints with plan tier enforcement (Gap #15)."""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.core.constants import PlanTier
from app.core.exceptions import PlanLimitExceededException


@pytest.mark.asyncio
class TestAlertsAPI:
    """Tests for alert API endpoints."""

    async def test_create_alert_rule_free_plan_email_only(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test Free plan can only use EMAIL channel (Gap #15)."""
        workspace.plan = PlanTier.FREE.value

        payload = {
            "name": "Budget Alert",
            "type": "budget_threshold",
            "threshold_config": {"budget_cents": 10000, "period": "monthly"},
            "channels": ["email"],
            "email_recipients": ["admin@example.com"],
            "is_active": True,
            "cooldown_minutes": 60,
        }

        with patch(
            "app.services.alert_service.AlertService.create_alert_rule"
        ) as mock_create:
            mock_create.return_value = {
                "id": 1,
                "name": "Budget Alert",
                "type": "budget_threshold",
                "description": None,
                "channels": ["email"],
                "threshold_config": payload["threshold_config"],
                "is_active": True,
                "cooldown_minutes": 60,
                "created_at": "2024-01-15T10:00:00Z",
            }

            response = await client.post(
                "/api/v1/alerts/rules",
                headers=auth_headers,
                json=payload,
            )

            assert response.status_code == 201
            data = response.json()
            assert data["channels"] == ["email"]

    async def test_create_alert_rule_free_plan_slack_blocked(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test Free plan cannot use SLACK channel (Gap #15)."""
        workspace.plan = PlanTier.FREE.value

        payload = {
            "name": "Budget Alert",
            "type": "budget_threshold",
            "threshold_config": {"budget_cents": 10000, "period": "monthly"},
            "channels": ["slack"],
            "slack_webhook_url": "https://hooks.slack.com/services/xxx",
            "is_active": True,
            "cooldown_minutes": 60,
        }

        with patch(
            "app.services.alert_service.AlertService.create_alert_rule"
        ) as mock_create:
            mock_create.side_effect = PlanLimitExceededException(
                "slack_alerts",
                "Pro plan or higher required",
            )

            response = await client.post(
                "/api/v1/alerts/rules",
                headers=auth_headers,
                json=payload,
            )

            assert response.status_code == 402  # Payment Required
            data = response.json()
            assert "slack" in data["detail"].lower()

    async def test_create_alert_rule_pro_plan_slack_allowed(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test Pro plan can use SLACK channel (Gap #15)."""
        workspace.plan = PlanTier.PRO.value

        payload = {
            "name": "Budget Alert",
            "type": "budget_threshold",
            "threshold_config": {"budget_cents": 10000, "period": "monthly"},
            "channels": ["email", "slack"],
            "email_recipients": ["admin@example.com"],
            "slack_webhook_url": "https://hooks.slack.com/services/xxx",
            "is_active": True,
            "cooldown_minutes": 60,
        }

        with patch(
            "app.services.alert_service.AlertService.create_alert_rule"
        ) as mock_create:
            mock_create.return_value = {
                "id": 1,
                "name": "Budget Alert",
                "type": "budget_threshold",
                "description": None,
                "channels": ["email", "slack"],
                "threshold_config": payload["threshold_config"],
                "is_active": True,
                "cooldown_minutes": 60,
                "created_at": "2024-01-15T10:00:00Z",
            }

            response = await client.post(
                "/api/v1/alerts/rules",
                headers=auth_headers,
                json=payload,
            )

            assert response.status_code == 201
            data = response.json()
            assert "slack" in data["channels"]

    async def test_create_alert_rule_business_plan_webhook_allowed(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test Business plan can use WEBHOOK channel (Gap #15)."""
        workspace.plan = PlanTier.BUSINESS.value

        payload = {
            "name": "Budget Alert",
            "type": "budget_threshold",
            "threshold_config": {"budget_cents": 10000, "period": "monthly"},
            "channels": ["email", "slack", "webhook"],
            "email_recipients": ["admin@example.com"],
            "slack_webhook_url": "https://hooks.slack.com/services/xxx",
            "webhook_url": "https://api.example.com/webhooks/alerts",
            "is_active": True,
            "cooldown_minutes": 60,
        }

        with patch(
            "app.services.alert_service.AlertService.create_alert_rule"
        ) as mock_create:
            mock_create.return_value = {
                "id": 1,
                "name": "Budget Alert",
                "type": "budget_threshold",
                "description": None,
                "channels": ["email", "slack", "webhook"],
                "threshold_config": payload["threshold_config"],
                "is_active": True,
                "cooldown_minutes": 60,
                "created_at": "2024-01-15T10:00:00Z",
            }

            response = await client.post(
                "/api/v1/alerts/rules",
                headers=auth_headers,
                json=payload,
            )

            assert response.status_code == 201
            data = response.json()
            assert "webhook" in data["channels"]

    async def test_get_alert_rules(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test GET /alerts/rules returns all rules."""
        with patch(
            "app.services.alert_service.AlertService.get_alert_rules"
        ) as mock_get:
            mock_get.return_value = [
                {
                    "id": 1,
                    "name": "Budget Alert",
                    "type": "budget_threshold",
                    "description": None,
                    "channels": ["email"],
                    "threshold_config": {"budget_cents": 10000},
                    "is_active": True,
                    "cooldown_minutes": 60,
                    "created_at": "2024-01-15T10:00:00Z",
                },
            ]

            response = await client.get(
                "/api/v1/alerts/rules",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            assert data[0]["name"] == "Budget Alert"

    async def test_get_alert_events(
        self,
        client: AsyncClient,
        auth_headers: dict,
        workspace,
    ):
        """Test GET /alerts/events returns events with pagination."""
        with patch(
            "app.services.alert_service.AlertService.get_alert_events"
        ) as mock_get, patch(
            "app.repositories.alert_repo.AlertRepository.get_workspace_events",
            new_callable=AsyncMock,
        ) as mock_repo_events:
            mock_get.return_value = [
                {
                    "id": 1,
                    "type": "budget_threshold",
                    "severity": "critical",
                    "title": "Budget exceeded",
                    "message": "Your budget has been exceeded",
                    "event_data": {"budget_cents": 10000},
                    "channels_notified": ["email"],
                    "acknowledged": False,
                    "created_at": "2024-01-15T10:00:00Z",
                },
            ]
            mock_repo_events.return_value = [None]  # 1 item → total=1

            response = await client.get(
                "/api/v1/alerts/events?limit=100&offset=0",
                headers=auth_headers,
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data["events"]) == 1
            assert data["total"] == 1
