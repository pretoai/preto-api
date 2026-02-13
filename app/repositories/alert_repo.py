"""Alert repository for data access."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert_event import AlertEvent
from app.models.alert_rule import AlertRule


class AlertRepository:
    """Repository for Alert model operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository."""
        self.db = db

    # Alert Rules

    async def get_rule_by_id(self, rule_id: int) -> AlertRule | None:
        """Get alert rule by ID."""
        result = await self.db.execute(select(AlertRule).where(AlertRule.id == rule_id))
        return result.scalar_one_or_none()

    async def get_workspace_rules(
        self,
        workspace_id: int,
        active_only: bool = True,
    ) -> list[AlertRule]:
        """Get all alert rules for workspace."""
        query = select(AlertRule).where(AlertRule.workspace_id == workspace_id)

        if active_only:
            query = query.where(AlertRule.is_active == True)  # noqa: E712

        result = await self.db.execute(query.order_by(AlertRule.created_at.desc()))
        return list(result.scalars().all())

    async def create_rule(self, **kwargs) -> AlertRule:
        """Create new alert rule."""
        rule = AlertRule(**kwargs)
        self.db.add(rule)
        await self.db.flush()
        await self.db.refresh(rule)
        return rule

    async def update_rule(self, rule: AlertRule, **kwargs) -> AlertRule:
        """Update alert rule."""
        for key, value in kwargs.items():
            setattr(rule, key, value)

        await self.db.flush()
        await self.db.refresh(rule)
        return rule

    async def delete_rule(self, rule: AlertRule) -> None:
        """Delete alert rule."""
        await self.db.delete(rule)
        await self.db.flush()

    # Alert Events

    async def get_event_by_id(self, event_id: int) -> AlertEvent | None:
        """Get alert event by ID."""
        result = await self.db.execute(select(AlertEvent).where(AlertEvent.id == event_id))
        return result.scalar_one_or_none()

    async def get_workspace_events(
        self,
        workspace_id: int,
        limit: int = 100,
        unacknowledged_only: bool = False,
    ) -> list[AlertEvent]:
        """Get alert events for workspace."""
        query = select(AlertEvent).where(AlertEvent.workspace_id == workspace_id)

        if unacknowledged_only:
            query = query.where(AlertEvent.acknowledged == False)  # noqa: E712

        query = query.order_by(AlertEvent.created_at.desc()).limit(limit)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_recent_events(
        self,
        workspace_id: int,
        limit: int = 5,
    ) -> list[AlertEvent]:
        """Get recent alert events (for notification bell - Gap #4)."""
        result = await self.db.execute(
            select(AlertEvent)
            .where(AlertEvent.workspace_id == workspace_id)
            .order_by(AlertEvent.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_unacknowledged_count(self, workspace_id: int) -> int:
        """Get count of unacknowledged events (for badge - Gap #4)."""
        result = await self.db.execute(
            select(AlertEvent).where(
                AlertEvent.workspace_id == workspace_id,
                AlertEvent.acknowledged == False,  # noqa: E712
            )
        )
        return len(result.all())

    async def create_event(self, **kwargs) -> AlertEvent:
        """Create new alert event."""
        event = AlertEvent(**kwargs)
        self.db.add(event)
        await self.db.flush()
        await self.db.refresh(event)
        return event

    async def acknowledge_event(
        self,
        event: AlertEvent,
        user_id: int,
    ) -> AlertEvent:
        """Acknowledge alert event (Gap #4)."""
        event.acknowledged = True
        event.acknowledged_at = datetime.now(timezone.utc)
        event.acknowledged_by_user_id = user_id

        await self.db.flush()
        await self.db.refresh(event)
        return event

    async def acknowledge_all_events(
        self,
        workspace_id: int,
        user_id: int,
    ) -> int:
        """Acknowledge all events for workspace."""
        events = await self.get_workspace_events(
            workspace_id,
            unacknowledged_only=True,
        )

        for event in events:
            await self.acknowledge_event(event, user_id)

        await self.db.flush()
        return len(events)
