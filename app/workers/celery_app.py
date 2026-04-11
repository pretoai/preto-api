"""Celery application configuration."""

from celery import Celery
from celery.schedules import crontab

import sentry_sdk

from app.config import settings

# Import all ORM models so SQLAlchemy's mapper registry is fully populated
# before any task creates a DB session. Without this, lazy-imported models
# (e.g. PIIMaskingRule) may be absent when the Workspace mapper initialises
# its relationships, causing InvalidRequestError across all Celery tasks.
import app.models  # noqa: F401, E402

sentry_sdk.init(
    dsn="https://1782131c04822fcb8aaf8af20d70d14d@o4511081174466560.ingest.us.sentry.io/4511089634050048",
    environment=settings.environment,
    release="preto-api@0.1.0",
    send_default_pii=True,
    enable_logs=True,
    traces_sample_rate=0.1 if settings.is_production else 1.0,
)

# Create Celery app
celery_app = Celery(
    "preto_worker",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

# Celery configuration
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=600,  # 10 minutes hard limit
    task_soft_time_limit=300,  # 5 minutes soft limit
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=50,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    result_expires=3600,  # 1 hour
)

# Auto-discover tasks
celery_app.autodiscover_tasks(
    [
        "app.workers.tasks.recommendation_task",
        "app.workers.tasks.alert_budget_task",
        "app.workers.tasks.alert_spike_task",
        "app.workers.tasks.alert_daily_task",
        "app.workers.tasks.alert_model_budget_task",
        "app.workers.tasks.retention_task",
        "app.workers.tasks.prompt_deletion_task",
        "app.workers.tasks.workspace_deletion_task",
        "app.workers.tasks.data_export_task",
        "app.workers.tasks.savings_tracking_task",
        "app.workers.tasks.weekly_report_task",
        "app.workers.tasks.invite_cleanup_task",
        "app.workers.tasks.email_task",
        "app.workers.tasks.routing_quality_check_task",
        "app.workers.tasks.savings_aggregation_task",
        "app.workers.tasks.semantic_clustering_task",
        "app.workers.tasks.billing_tasks",
        "app.workers.tasks.dispatch_notification_task",
        "app.workers.tasks.snooze_expiry_task",
        "app.workers.tasks.recommendation_expiry_task",
        "app.workers.tasks.predictive_alert_task",
        "app.workers.tasks.chargeback_task",
        "app.workers.tasks.daily_digest_task",
        "app.workers.tasks.forecast_accuracy_task",
        "app.workers.tasks.dev_recommendation_task",
        "app.workers.tasks.developer_digest_task",
        "app.workers.tasks.weekly_digest_task",
        "app.workers.ml_tasks",
        "app.workers.pricing_tasks",
    ]
)

# Beat schedule (periodic tasks)
celery_app.conf.beat_schedule = {
    # Recommendation detection - nightly at 03:00 UTC
    "detect-recommendations": {
        "task": "app.workers.tasks.recommendation_task.detect_recommendations_task",
        "schedule": crontab(hour=3, minute=0),
    },
    # Budget threshold alerts - every 5 minutes
    "check-budget-alerts": {
        "task": "app.workers.tasks.alert_budget_task.check_budget_alerts_task",
        "schedule": crontab(minute="*/5"),
    },
    # Model budget alerts - every 5 minutes (Gap #10)
    "check-model-budget-alerts": {
        "task": "app.workers.tasks.alert_model_budget_task.check_model_budget_alerts_task",
        "schedule": crontab(minute="*/5"),
    },
    # Cost spike alerts - every hour
    "check-spike-alerts": {
        "task": "app.workers.tasks.alert_spike_task.check_spike_alerts_task",
        "schedule": crontab(minute=0),
    },
    # Daily summary alerts - every hour (checks if ready to send)
    "check-daily-summary-alerts": {
        "task": "app.workers.tasks.alert_daily_task.check_daily_summary_alerts_task",
        "schedule": crontab(minute=0),
    },
    # Data retention cleanup - nightly at 02:00 UTC
    "cleanup-old-data": {
        "task": "app.workers.tasks.retention_task.cleanup_old_data_task",
        "schedule": crontab(hour=2, minute=0),
    },
    # Prompt deletion (Gap #3) - nightly at 02:30 UTC
    "delete-disabled-prompts": {
        "task": "app.workers.tasks.prompt_deletion_task.delete_disabled_prompts_task",
        "schedule": crontab(hour=2, minute=30),
    },
    # Workspace deletion (Gap #2) - nightly at 05:00 UTC
    "process-workspace-deletions": {
        "task": "app.workers.tasks.workspace_deletion_task.process_workspace_deletions_task",
        "schedule": crontab(hour=5, minute=0),
    },
    # Savings tracking - nightly at 04:00 UTC
    "track-recommendation-savings": {
        "task": "app.workers.tasks.savings_tracking_task.track_recommendation_savings_task",
        "schedule": crontab(hour=4, minute=0),
    },
    # Weekly reports - Monday at 09:00 UTC
    "send-weekly-reports": {
        "task": "app.workers.tasks.weekly_report_task.send_weekly_reports_task",
        "schedule": crontab(day_of_week=1, hour=9, minute=0),
    },
    # Invite cleanup - nightly at 01:00 UTC
    "cleanup-expired-invites": {
        "task": "app.workers.tasks.invite_cleanup_task.cleanup_expired_invites_task",
        "schedule": crontab(hour=1, minute=0),
    },
    # Routing quality check - every hour
    "check-routing-quality": {
        "task": "app.workers.tasks.routing_quality_check_task.check_routing_quality_task",
        "schedule": crontab(minute=0),
    },
    # Daily savings aggregation - 05:00 UTC
    "aggregate-daily-savings": {
        "task": "app.workers.tasks.savings_aggregation_task.aggregate_savings_task",
        "schedule": crontab(hour=5, minute=0),
    },
    # Weekly semantic clustering - Sunday 02:00 UTC
    "semantic-clustering": {
        "task": "app.workers.tasks.semantic_clustering_task.semantic_clustering_task",
        "schedule": crontab(day_of_week=0, hour=2, minute=0),
    },
    # Halted subscription cleanup - daily at 06:00 UTC
    "cleanup-halted-subscriptions": {
        "task": "app.workers.tasks.billing_tasks.cleanup_halted_subscriptions_task",
        "schedule": crontab(hour=6, minute=0),
    },
    # Snooze expiry - hourly (RC-05)
    "process-snooze-expiry": {
        "task": "app.workers.tasks.snooze_expiry_task.snooze_expiry_task",
        "schedule": crontab(minute=30),
    },
    # Recommendation expiry - nightly at 03:30 UTC (RC-11)
    "expire-stale-recommendations": {
        "task": "app.workers.tasks.recommendation_expiry_task.recommendation_expiry_task",
        "schedule": crontab(hour=3, minute=30),
    },
    # Daily forecast generation dispatch - 05:30 UTC
    "dispatch-daily-forecasts": {
        "task": "app.workers.ml_tasks.dispatch_forecast_task",
        "schedule": crontab(hour=5, minute=30),
    },
    # Predictive budget alerts - 06:00 UTC (after forecasts are generated)
    "check-predictive-budget-alerts": {
        "task": "app.workers.tasks.predictive_alert_task.predictive_alert_check_task",
        "schedule": crontab(hour=6, minute=0),
    },
    # Monthly chargeback reports - 1st of month, 08:00 UTC
    "send-monthly-chargeback-reports": {
        "task": "app.workers.tasks.chargeback_task.monthly_chargeback_report_task",
        "schedule": crontab(hour=8, minute=0, day_of_month=1),
    },
    # Forecast accuracy backfill — 04:30 UTC (after savings tracking at 04:00)
    "forecast-accuracy-backfill": {
        "task": "app.workers.tasks.forecast_accuracy_task.forecast_accuracy_task",
        "schedule": crontab(hour=4, minute=30),
    },
    # Daily Slack digest — 07:00 UTC (after forecasts + predictive alerts)
    "send-daily-slack-digest": {
        "task": "app.workers.tasks.daily_digest_task.send_daily_digest_task",
        "schedule": crontab(hour=7, minute=0),
    },
    # Developer recommendation detection — daily at 03:30 UTC (7-day lookback)
    "detect-dev-recommendations": {
        "task": "app.workers.tasks.dev_recommendation_task.detect_dev_recommendations_task",
        "schedule": crontab(hour=3, minute=30),
    },
    # Weekly developer recommendation detection — Sunday 04:00 UTC (14-day lookback, P1+P2 rules)
    "detect-dev-recommendations-weekly": {
        "task": "app.workers.tasks.dev_recommendation_task.detect_dev_recommendations_weekly_task",
        "schedule": crontab(day_of_week=0, hour=4, minute=0),
    },
    # Monthly developer recommendation detection — 1st of month 05:05 UTC (P3 behavioral rules)
    "detect-dev-recommendations-monthly": {
        "task": "app.workers.tasks.dev_recommendation_task.detect_dev_recommendations_monthly_task",
        "schedule": crontab(day_of_month=1, hour=5, minute=5),
    },
    # Daily developer usage digest — 08:00 UTC
    "send-daily-dev-digest": {
        "task": "app.workers.tasks.developer_digest_task.send_daily_dev_digest",
        "schedule": crontab(hour=8, minute=0),
    },
    # Weekly developer digest — Monday 08:00 UTC
    "generate-weekly-dev-digests": {
        "task": "app.workers.tasks.weekly_digest_task.generate_weekly_dev_digests_task",
        "schedule": crontab(day_of_week=1, hour=8, minute=0),
    },
    # LiteLLM pricing sync — 03:15 UTC daily (offset from 03:00 recommendation task)
    "sync-litellm-pricing": {
        "task": "app.workers.pricing_tasks.sync_litellm_pricing_task",
        "schedule": crontab(hour=3, minute=15),
    },
    # OpenRouter price validation — every 6 hours
    "validate-openrouter-pricing": {
        "task": "app.workers.pricing_tasks.validate_openrouter_pricing_task",
        "schedule": crontab(minute=0, hour="*/6"),
    },
}
