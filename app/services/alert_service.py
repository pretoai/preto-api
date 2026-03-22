"""Alert service with plan tier enforcement (Gap #15)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AlertChannel, PlanTier, can_use_alert_channel
from app.core.exceptions import PlanLimitExceededException
from app.models.workspace import Workspace
from app.repositories.alert_repo import AlertRepository


class AlertService:
    """Service for alert operations with plan tier enforcement."""

    def __init__(self, db: AsyncSession):
        """Initialize service."""
        self.db = db
        self.alert_repo = AlertRepository(db)

    async def create_alert_rule(
        self,
        workspace: Workspace,
        name: str,
        alert_type: str,
        threshold_config: dict,
        channels: list[str],
        created_by_user_id: int,
        **kwargs,
    ) -> dict:
        """
        Create alert rule with plan tier enforcement (Gap #15).

        Plan Tier Enforcement:
        - Free: EMAIL only
        - Pro: EMAIL + SLACK
        - Business: EMAIL + SLACK + WEBHOOK

        Args:
            workspace: Workspace object (for plan checking)
            name: Alert name
            alert_type: Alert type
            threshold_config: Threshold configuration
            channels: Notification channels
            created_by_user_id: Creator user ID
            **kwargs: Additional fields

        Returns:
            Created alert rule dict

        Raises:
            PlanLimitExceededException: If channel not allowed for plan tier
        """
        # Validate channels against plan tier (Gap #15)
        plan = PlanTier(workspace.plan)

        for channel in channels:
            alert_channel = AlertChannel(channel)

            if not can_use_alert_channel(plan, alert_channel):
                # Provide upgrade message
                if alert_channel == AlertChannel.SLACK:
                    raise PlanLimitExceededException(
                        "slack_alerts",
                        "Pro plan or higher (currently: Free)",
                    )
                elif alert_channel == AlertChannel.WEBHOOK:
                    raise PlanLimitExceededException(
                        "webhook_alerts",
                        "Business plan (currently: " + workspace.plan + ")",
                    )

        # Create alert rule
        rule = await self.alert_repo.create_rule(
            workspace_id=workspace.id,
            created_by_user_id=created_by_user_id,
            name=name,
            type=alert_type,
            threshold_config=threshold_config,
            channels=channels,
            **kwargs,
        )

        await self.db.commit()

        return {
            "id": rule.id,
            "name": rule.name,
            "type": rule.type,
            "description": rule.description,
            "channels": rule.channels,
            "threshold_config": rule.threshold_config,
            "is_active": rule.is_active,
            "cooldown_minutes": rule.cooldown_minutes,
            "created_at": rule.created_at.isoformat(),
        }

    async def get_alert_rules(self, workspace_id: int) -> list[dict]:
        """Get all alert rules for workspace."""
        rules = await self.alert_repo.get_workspace_rules(workspace_id)

        return [
            {
                "id": rule.id,
                "name": rule.name,
                "type": rule.type,
                "description": rule.description,
                "threshold_config": rule.threshold_config,
                "channels": rule.channels,
                "is_active": rule.is_active,
                "cooldown_minutes": rule.cooldown_minutes,
                "created_at": rule.created_at.isoformat(),
            }
            for rule in rules
        ]

    async def update_alert_rule(
        self,
        rule_id: int,
        workspace: Workspace,
        **kwargs,
    ) -> dict:
        """Update alert rule with plan tier enforcement."""
        rule = await self.alert_repo.get_rule_by_id(rule_id)

        if not rule:
            raise ValueError("Alert rule not found")

        # If channels are being updated, validate against plan
        if "channels" in kwargs:
            plan = PlanTier(workspace.plan)
            for channel in kwargs["channels"]:
                alert_channel = AlertChannel(channel)
                if not can_use_alert_channel(plan, alert_channel):
                    raise PlanLimitExceededException(
                        f"{channel}_alerts",
                        "Requires plan upgrade",
                    )

        rule = await self.alert_repo.update_rule(rule, **kwargs)
        await self.db.commit()

        return {
            "id": rule.id,
            "name": rule.name,
            "type": rule.type,
            "description": rule.description,
            "channels": rule.channels,
            "threshold_config": rule.threshold_config,
            "is_active": rule.is_active,
            "cooldown_minutes": rule.cooldown_minutes,
            "created_at": rule.created_at.isoformat(),
        }

    async def delete_alert_rule(self, rule_id: int) -> None:
        """Delete alert rule."""
        rule = await self.alert_repo.get_rule_by_id(rule_id)

        if not rule:
            raise ValueError("Alert rule not found")

        await self.alert_repo.delete_rule(rule)
        await self.db.commit()

    async def get_alert_events(
        self,
        workspace_id: int,
        limit: int = 100,
    ) -> list[dict]:
        """Get alert events for workspace."""
        events = await self.alert_repo.get_workspace_events(workspace_id, limit)

        return [
            {
                "id": event.id,
                "type": event.type,
                "severity": event.severity,
                "title": event.title,
                "message": event.message,
                "event_data": event.event_data,
                "channels_notified": event.channels_notified,
                "acknowledged": event.acknowledged,
                "created_at": event.created_at.isoformat(),
            }
            for event in events
        ]
