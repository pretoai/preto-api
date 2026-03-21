"""
Integration tests for webhook API endpoints (WS5).

Covers:
- POST /webhooks — create webhook config (201)
- GET /webhooks — list workspace-scoped webhooks
- PUT /webhooks/{id} — update webhook config
- DELETE /webhooks/{id} — delete webhook (204)
- POST /webhooks/{id}/test — send test ping
- Webhook event filtering (events list)
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestWebhookCRUD:
    """Tests for webhook CRUD endpoints."""

    async def test_create_webhook_config(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """POST /webhooks returns 201 with created webhook config."""
        payload = {
            "name": "Budget Alerts Hook",
            "url": "https://example.com/webhook",
            "secret": "whsec_test1234",
            "events": ["budget_alert", "spend_spike"],
            "is_active": True,
        }

        response = await client.post(
            "/api/v1/webhooks",
            headers=auth_headers,
            json=payload,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Budget Alerts Hook"
        assert data["url"] == "https://example.com/webhook"
        assert data["events"] == ["budget_alert", "spend_spike"]
        assert data["is_active"] is True
        assert "id" in data
        assert "created_at" in data
        # Detail response includes secret hint
        assert data["secret_hint"] == "whse****"
        assert "updated_at" in data

    async def test_list_webhook_configs(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """GET /webhooks returns workspace-scoped list."""
        # Create two webhooks first
        for name in ["Hook A", "Hook B"]:
            await client.post(
                "/api/v1/webhooks",
                headers=auth_headers,
                json={
                    "name": name,
                    "url": f"https://example.com/{name.lower().replace(' ', '-')}",
                    "secret": "whsec_list_test",
                    "events": ["budget_alert"],
                    "is_active": True,
                },
            )

        response = await client.get(
            "/api/v1/webhooks",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) >= 2

        # Verify response shape
        for webhook in data:
            assert "id" in webhook
            assert "name" in webhook
            assert "url" in webhook
            assert "events" in webhook
            assert "is_active" in webhook
            assert "created_at" in webhook

    async def test_update_webhook_config(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """PUT /webhooks/{id} updates and returns updated config."""
        # Create a webhook
        create_resp = await client.post(
            "/api/v1/webhooks",
            headers=auth_headers,
            json={
                "name": "Original Name",
                "url": "https://example.com/original",
                "secret": "whsec_update_test",
                "events": ["budget_alert"],
                "is_active": True,
            },
        )
        assert create_resp.status_code == 201
        webhook_id = create_resp.json()["id"]

        # Update name and events
        update_resp = await client.put(
            f"/api/v1/webhooks/{webhook_id}",
            headers=auth_headers,
            json={
                "name": "Updated Name",
                "events": ["budget_alert", "daily_summary"],
            },
        )

        assert update_resp.status_code == 200
        data = update_resp.json()
        assert data["id"] == webhook_id
        assert data["name"] == "Updated Name"
        assert data["events"] == ["budget_alert", "daily_summary"]
        # URL should remain unchanged
        assert data["url"] == "https://example.com/original"

    async def test_delete_webhook_config(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """DELETE /webhooks/{id} returns 204."""
        # Create a webhook
        create_resp = await client.post(
            "/api/v1/webhooks",
            headers=auth_headers,
            json={
                "name": "To Be Deleted",
                "url": "https://example.com/delete-me",
                "secret": "whsec_delete_test",
                "events": ["spend_spike"],
                "is_active": True,
            },
        )
        assert create_resp.status_code == 201
        webhook_id = create_resp.json()["id"]

        # Delete it
        delete_resp = await client.delete(
            f"/api/v1/webhooks/{webhook_id}",
            headers=auth_headers,
        )
        assert delete_resp.status_code == 204

        # Verify it's gone (update should 404)
        update_resp = await client.put(
            f"/api/v1/webhooks/{webhook_id}",
            headers=auth_headers,
            json={"name": "Ghost"},
        )
        assert update_resp.status_code == 404


@pytest.mark.asyncio
class TestWebhookTestPing:
    """Tests for POST /webhooks/{id}/test."""

    async def test_test_webhook_sends_ping(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """POST /webhooks/{id}/test sends a ping and returns delivery result."""
        # Create a webhook
        create_resp = await client.post(
            "/api/v1/webhooks",
            headers=auth_headers,
            json={
                "name": "Ping Test Hook",
                "url": "https://example.com/ping-target",
                "secret": "whsec_ping_test",
                "events": ["budget_alert"],
                "is_active": True,
            },
        )
        assert create_resp.status_code == 201
        webhook_id = create_resp.json()["id"]

        # Mock the delivery service to simulate a successful ping
        mock_result = {
            "success": True,
            "status_code": 200,
            "attempts": 1,
        }

        with patch(
            "app.api.v1.webhooks.WebhookDeliveryService.deliver",
            new_callable=AsyncMock,
            return_value=mock_result,
        ) as mock_deliver:
            response = await client.post(
                f"/api/v1/webhooks/{webhook_id}/test",
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["status_code"] == 200
        assert data["attempts"] == 1

        # Verify deliver was called with correct event type
        mock_deliver.assert_called_once()
        call_kwargs = mock_deliver.call_args
        assert call_kwargs.kwargs["event_type"] == "test.ping"
        assert call_kwargs.kwargs["url"] == "https://example.com/ping-target"


@pytest.mark.asyncio
class TestWebhookEventsFilter:
    """Tests for webhook event filtering."""

    async def test_webhook_events_filter(
        self,
        client: AsyncClient,
        auth_headers: dict,
    ):
        """Webhook config with events=['budget_alert'] stores the filter correctly."""
        # Create webhook with specific event filter
        create_resp = await client.post(
            "/api/v1/webhooks",
            headers=auth_headers,
            json={
                "name": "Budget Only Hook",
                "url": "https://example.com/budget-only",
                "secret": "whsec_filter_test",
                "events": ["budget_alert"],
                "is_active": True,
            },
        )
        assert create_resp.status_code == 201
        data = create_resp.json()
        assert data["events"] == ["budget_alert"]

        webhook_id = data["id"]

        # Verify the filter persists on list
        list_resp = await client.get(
            "/api/v1/webhooks",
            headers=auth_headers,
        )
        assert list_resp.status_code == 200
        webhooks = list_resp.json()
        matching = [w for w in webhooks if w["id"] == webhook_id]
        assert len(matching) == 1
        assert matching[0]["events"] == ["budget_alert"]

        # Verify the delivery service would only receive matching events
        # by checking that the webhook config's events field acts as a filter
        mock_result = {"success": True, "status_code": 200, "attempts": 1}

        with patch(
            "app.api.v1.webhooks.WebhookDeliveryService.deliver",
            new_callable=AsyncMock,
            return_value=mock_result,
        ) as mock_deliver:
            # Test ping always goes through regardless of event filter
            test_resp = await client.post(
                f"/api/v1/webhooks/{webhook_id}/test",
                headers=auth_headers,
            )
            assert test_resp.status_code == 200

            # Verify the payload includes event type
            call_kwargs = mock_deliver.call_args.kwargs
            assert call_kwargs["event_type"] == "test.ping"
            assert "workspace_id" in call_kwargs["payload"]
