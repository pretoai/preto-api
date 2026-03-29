"""Alert engine for evaluating alert rules (5 types)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clickhouse import get_clickhouse_client
from app.core.constants import AlertSeverity, AlertType
from app.repositories.alert_repo import AlertRepository


class AlertEngine:
    """Engine for evaluating alert rules and creating events."""

    def __init__(self, db: AsyncSession):
        """Initialize engine."""
        self.db = db
        self.alert_repo = AlertRepository(db)

    async def evaluate_budget_threshold_alert(
        self,
        workspace_id: int,
        threshold_config: dict[str, Any],
    ) -> dict | None:
        """
        Evaluate budget threshold alert (workspace-level).

        threshold_config:
        {
            "budget_cents": 10000,  # $100
            "period": "monthly"  # monthly | weekly | daily
        }

        Returns:
            Alert event data if threshold exceeded, None otherwise
        """
        budget_cents = threshold_config.get("budget_cents") or threshold_config.get("threshold")
        if not budget_cents:
            raise ValueError(
                f"threshold_config missing 'budget_cents' or 'threshold' key, got keys: {list(threshold_config.keys())}"
            )
        period = threshold_config.get("period", "monthly")

        # Calculate date range
        now = datetime.now(UTC)
        if period == "daily":
            start_date = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "weekly":
            start_date = now - timedelta(days=now.weekday())
            start_date = start_date.replace(hour=0, minute=0, second=0, microsecond=0)
        else:  # monthly
            start_date = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        # Query ClickHouse for total cost
        ch_client = get_clickhouse_client()
        query = """
        SELECT SUM(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND timestamp >= {start_date:DateTime}
          AND timestamp < {end_date:DateTime}
        """
        result = ch_client.query(
            query,
            parameters={
                "workspace_id": workspace_id,
                "start_date": start_date,
                "end_date": now,
            },
        )

        total_cost_cents = result.first_row[0] if result.row_count > 0 and result.first_row[0] else 0
        percentage = (total_cost_cents / budget_cents * 100) if budget_cents > 0 else 0

        # Trigger if over budget
        if total_cost_cents >= budget_cents:
            return {
                "type": AlertType.BUDGET_THRESHOLD.value,
                "severity": AlertSeverity.CRITICAL.value
                if percentage >= 100
                else AlertSeverity.WARNING.value,
                "title": f"{period.capitalize()} budget exceeded",
                "message": f"Your {period} spending (${total_cost_cents / 100:.2f}) has exceeded your budget of ${budget_cents / 100:.2f} ({percentage:.1f}%).",
                "event_data": {
                    "budget_cents": budget_cents,
                    "actual_cost_cents": total_cost_cents,
                    "percentage": round(percentage, 2),
                    "period": period,
                    "start_date": start_date.isoformat(),
                },
            }

        return None

    async def evaluate_model_budget_alert(
        self,
        workspace_id: int,
        threshold_config: dict[str, Any],
    ) -> dict | None:
        """
        Evaluate model-specific budget alert (Gap #10).

        threshold_config:
        {
            "model": "gpt-4",
            "budget_cents": 5000,
            "period": "monthly"
        }

        Returns:
            Alert event data if threshold exceeded, None otherwise
        """
        model = threshold_config["model"]
        budget_cents = threshold_config.get("budget_cents") or threshold_config.get("threshold")
        if not budget_cents:
            raise ValueError(
                f"threshold_config missing 'budget_cents' or 'threshold' key, got keys: {list(threshold_config.keys())}"
            )
        period = threshold_config.get("period", "monthly")

        # Calculate date range
        now = datetime.now(UTC)
        if period == "daily":
            start_date = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "weekly":
            start_date = now - timedelta(days=now.weekday())
            start_date = start_date.replace(hour=0, minute=0, second=0, microsecond=0)
        else:  # monthly
            start_date = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        # Query ClickHouse for model cost
        ch_client = get_clickhouse_client()
        query = """
        SELECT SUM(total_cost_cents) as total_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND model = {model:String}
          AND timestamp >= {start_date:DateTime}
          AND timestamp < {end_date:DateTime}
        """
        result = ch_client.query(
            query,
            {
                "workspace_id": workspace_id,
                "model": model,
                "start_date": start_date,
                "end_date": now,
            },
        )

        total_cost_cents = result.first_row[0] if result.row_count > 0 and result.first_row[0] else 0
        percentage = (total_cost_cents / budget_cents * 100) if budget_cents > 0 else 0

        # Trigger if over budget
        if total_cost_cents >= budget_cents:
            return {
                "type": AlertType.MODEL_BUDGET_THRESHOLD.value,
                "severity": AlertSeverity.CRITICAL.value
                if percentage >= 100
                else AlertSeverity.WARNING.value,
                "title": f"{model} budget exceeded",
                "message": f"Your {period} spending on {model} (${total_cost_cents / 100:.2f}) has exceeded your budget of ${budget_cents / 100:.2f} ({percentage:.1f}%).",
                "event_data": {
                    "model": model,
                    "budget_cents": budget_cents,
                    "actual_cost_cents": total_cost_cents,
                    "percentage": round(percentage, 2),
                    "period": period,
                    "start_date": start_date.isoformat(),
                },
            }

        return None

    async def evaluate_cost_spike_alert(
        self,
        workspace_id: int,
        threshold_config: dict[str, Any],
    ) -> dict | None:
        """
        Evaluate cost spike alert (>50% above 7-day average).

        threshold_config:
        {
            "threshold_percentage": 50,  # % above average
            "lookback_days": 7
        }

        Returns:
            Alert event data if spike detected, None otherwise
        """
        threshold_percentage = threshold_config.get("threshold_percentage", 50)
        lookback_days = threshold_config.get("lookback_days", 7)

        now = datetime.now(UTC)
        lookback_start = now - timedelta(days=lookback_days)
        current_hour_start = now.replace(minute=0, second=0, microsecond=0)

        # Query ClickHouse for average hourly cost
        ch_client = get_clickhouse_client()
        avg_query = """
        SELECT AVG(hourly_cost) as avg_cost
        FROM (
            SELECT toStartOfHour(timestamp) as hour, SUM(total_cost_cents) as hourly_cost
            FROM llm_requests
            WHERE workspace_id = {workspace_id:UInt32}
              AND timestamp >= {lookback_start:DateTime}
              AND timestamp < {current_hour:DateTime}
            GROUP BY hour
        )
        """
        avg_result = ch_client.query(
            avg_query,
            parameters={
                "workspace_id": workspace_id,
                "lookback_start": lookback_start,
                "current_hour": current_hour_start,
            },
        )

        avg_cost_cents = avg_result.first_row[0] if avg_result.row_count > 0 and avg_result.first_row[0] else 0

        # Query current hour cost
        current_query = """
        SELECT SUM(total_cost_cents) as current_cost
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND timestamp >= {current_hour:DateTime}
          AND timestamp < {now:DateTime}
        """
        current_result = ch_client.query(
            current_query,
            parameters={
                "workspace_id": workspace_id,
                "current_hour": current_hour_start,
                "now": now,
            },
        )

        current_cost_cents = (
            current_result.first_row[0] if current_result.row_count > 0 and current_result.first_row[0] else 0
        )

        if avg_cost_cents > 0:
            spike_percentage = (
                (current_cost_cents - avg_cost_cents) / avg_cost_cents * 100
            )

            if spike_percentage >= threshold_percentage:
                return {
                    "type": AlertType.COST_SPIKE.value,
                    "severity": AlertSeverity.WARNING.value,
                    "title": "Cost spike detected",
                    "message": f"Your hourly cost (${current_cost_cents / 100:.2f}) is {spike_percentage:.1f}% higher than your {lookback_days}-day average (${avg_cost_cents / 100:.2f}).",
                    "event_data": {
                        "current_cost_cents": current_cost_cents,
                        "average_cost_cents": round(avg_cost_cents, 2),
                        "spike_percentage": round(spike_percentage, 2),
                        "threshold_percentage": threshold_percentage,
                        "lookback_days": lookback_days,
                    },
                }

        return None

    async def evaluate_daily_summary_alert(
        self,
        workspace_id: int,
        threshold_config: dict[str, Any],
    ) -> dict | None:
        """
        Evaluate daily summary alert (sent once per day).

        threshold_config:
        {
            "send_time": "09:00"  # UTC time
        }

        Returns:
            Alert event data with daily summary
        """
        now = datetime.now(UTC)
        yesterday = now - timedelta(days=1)
        yesterday_start = yesterday.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_end = yesterday_start + timedelta(days=1)

        # Query ClickHouse for yesterday's stats
        ch_client = get_clickhouse_client()
        query = """
        SELECT
            COUNT(*) as total_requests,
            SUM(total_cost_cents) as total_cost,
            COUNT(DISTINCT model) as models_used,
            COUNT(DISTINCT end_user_id) as unique_users
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND timestamp >= {start:DateTime}
          AND timestamp < {end:DateTime}
        """
        result = ch_client.query(
            query,
            parameters={
                "workspace_id": workspace_id,
                "start": yesterday_start,
                "end": yesterday_end,
            },
        )

        if result.row_count > 0 and result.first_row:
            total_requests, total_cost, models_used, unique_users = result.first_row
            total_requests = total_requests or 0
            total_cost = total_cost or 0
            models_used = models_used or 0
            unique_users = unique_users or 0

            return {
                "type": AlertType.DAILY_SUMMARY.value,
                "severity": AlertSeverity.INFO.value,
                "title": f"Daily summary for {yesterday_start.strftime('%Y-%m-%d')}",
                "message": f"Yesterday: {total_requests:,} requests, ${total_cost / 100:.2f} spent, {models_used} models used, {unique_users} unique users.",
                "event_data": {
                    "date": yesterday_start.strftime("%Y-%m-%d"),
                    "total_requests": total_requests,
                    "total_cost_cents": total_cost,
                    "models_used": models_used,
                    "unique_users": unique_users,
                },
            }

        return None

    async def evaluate_error_rate_alert(
        self,
        workspace_id: int,
        threshold_config: dict[str, Any],
    ) -> dict | None:
        """
        Evaluate error rate alert (>5% errors in last hour).

        threshold_config:
        {
            "threshold_percentage": 5.0,
            "lookback_minutes": 60
        }

        Returns:
            Alert event data if error rate exceeded, None otherwise
        """
        threshold_percentage = threshold_config.get("threshold_percentage", 5.0)
        lookback_minutes = threshold_config.get("lookback_minutes", 60)

        now = datetime.now(UTC)
        lookback_start = now - timedelta(minutes=lookback_minutes)

        # Query ClickHouse for error rate
        ch_client = get_clickhouse_client()
        query = """
        SELECT
            COUNT(*) as total_requests,
            SUM(CASE WHEN status_code >= 400 THEN 1 ELSE 0 END) as error_requests
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND timestamp >= {start:DateTime}
          AND timestamp < {end:DateTime}
        """
        result = ch_client.query(
            query,
            parameters={
                "workspace_id": workspace_id,
                "start": lookback_start,
                "end": now,
            },
        )

        if result.row_count > 0 and result.first_row:
            total_requests, error_requests = result.first_row
            total_requests = total_requests or 0
            error_requests = error_requests or 0

            if total_requests > 0:
                error_rate = (error_requests / total_requests) * 100

                if error_rate >= threshold_percentage:
                    return {
                        "type": AlertType.ERROR_RATE.value,
                        "severity": AlertSeverity.CRITICAL.value
                        if error_rate >= 10
                        else AlertSeverity.WARNING.value,
                        "title": "High error rate detected",
                        "message": f"Your error rate ({error_rate:.1f}%) has exceeded the threshold of {threshold_percentage}%. {error_requests} of {total_requests} requests failed in the last {lookback_minutes} minutes.",
                        "event_data": {
                            "error_rate": round(error_rate, 2),
                            "threshold_percentage": threshold_percentage,
                            "error_requests": error_requests,
                            "total_requests": total_requests,
                            "lookback_minutes": lookback_minutes,
                        },
                    }

        return None

    async def evaluate_rule(
        self,
        rule_id: int,
        workspace_id: int,
    ) -> dict | None:
        """
        Evaluate a single alert rule.

        Args:
            rule_id: Alert rule ID
            workspace_id: Workspace ID

        Returns:
            Alert event data if triggered, None otherwise
        """
        rule = await self.alert_repo.get_rule_by_id(rule_id)

        if not rule or not rule.is_active:
            return None

        # Evaluate based on type
        if rule.type == AlertType.BUDGET_THRESHOLD.value:
            return await self.evaluate_budget_threshold_alert(
                workspace_id,
                rule.threshold_config,
            )
        elif rule.type == AlertType.MODEL_BUDGET_THRESHOLD.value:
            return await self.evaluate_model_budget_alert(
                workspace_id,
                rule.threshold_config,
            )
        elif rule.type == AlertType.COST_SPIKE.value:
            return await self.evaluate_cost_spike_alert(
                workspace_id,
                rule.threshold_config,
            )
        elif rule.type == AlertType.DAILY_SUMMARY.value:
            return await self.evaluate_daily_summary_alert(
                workspace_id,
                rule.threshold_config,
            )
        elif rule.type == AlertType.ERROR_RATE.value:
            return await self.evaluate_error_rate_alert(
                workspace_id,
                rule.threshold_config,
            )

        return None
