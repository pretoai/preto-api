"""Prometheus metrics configuration."""

from prometheus_client import Counter, Gauge, Histogram, generate_latest
from prometheus_client.core import CollectorRegistry

# Create registry
registry = CollectorRegistry()

# HTTP Metrics
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
    registry=registry,
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0],
    registry=registry,
)

http_requests_in_progress = Gauge(
    "http_requests_in_progress",
    "HTTP requests currently in progress",
    ["method", "endpoint"],
    registry=registry,
)

# Database Metrics
db_connections_active = Gauge(
    "db_connections_active",
    "Active database connections",
    ["pool"],
    registry=registry,
)

db_query_duration_seconds = Histogram(
    "db_query_duration_seconds",
    "Database query duration in seconds",
    ["query_type"],
    buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0],
    registry=registry,
)

# ClickHouse Metrics
clickhouse_queries_total = Counter(
    "clickhouse_queries_total",
    "Total ClickHouse queries",
    ["query_type"],
    registry=registry,
)

clickhouse_query_duration_seconds = Histogram(
    "clickhouse_query_duration_seconds",
    "ClickHouse query duration in seconds",
    ["query_type"],
    buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0],
    registry=registry,
)

# Redis Metrics
redis_operations_total = Counter(
    "redis_operations_total",
    "Total Redis operations",
    ["operation"],
    registry=registry,
)

# Celery Worker Metrics
celery_tasks_total = Counter(
    "celery_tasks_total",
    "Total Celery tasks",
    ["task", "status"],
    registry=registry,
)

celery_task_duration_seconds = Histogram(
    "celery_task_duration_seconds",
    "Celery task duration in seconds",
    ["task"],
    buckets=[1, 5, 10, 30, 60, 120, 300],
    registry=registry,
)

# Business Metrics
api_keys_total = Gauge(
    "api_keys_total",
    "Total active API keys",
    ["workspace_id"],
    registry=registry,
)

workspaces_total = Gauge(
    "workspaces_total",
    "Total workspaces",
    ["plan"],
    registry=registry,
)

recommendations_total = Gauge(
    "recommendations_total",
    "Total recommendations",
    ["status"],
    registry=registry,
)

alerts_fired_total = Counter(
    "alerts_fired_total",
    "Total alerts fired",
    ["type", "severity"],
    registry=registry,
)


def get_metrics() -> bytes:
    """
    Get Prometheus metrics in exposition format.

    Returns:
        Metrics data as bytes
    """
    return generate_latest(registry)
