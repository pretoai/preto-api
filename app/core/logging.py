"""Structured JSON logging configuration."""

import logging
import sys
from datetime import datetime, timezone
from typing import Any

import structlog


def setup_logging(log_level: str = "INFO") -> None:
    """
    Configure structured JSON logging with structlog.

    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    """
    # Configure structlog processors
    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    # Production: JSON output
    # Development: Console output with colors
    if log_level == "DEBUG":
        processors = shared_processors + [
            structlog.dev.ConsoleRenderer(),
        ]
    else:
        processors = shared_processors + [
            structlog.processors.dict_tracebacks,
            structlog.processors.JSONRenderer(),
        ]

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # Configure standard library logging
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, log_level.upper()),
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """
    Get structured logger instance.

    Args:
        name: Logger name (typically __name__)

    Returns:
        Configured structlog logger
    """
    return structlog.get_logger(name)


def log_api_request(
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
    request_id: str,
    user_id: int | None = None,
    workspace_id: int | None = None,
    error: str | None = None,
) -> None:
    """
    Log API request with structured data.

    Args:
        method: HTTP method
        path: Request path
        status_code: Response status code
        duration_ms: Request duration in milliseconds
        request_id: Request ID
        user_id: Optional user ID
        workspace_id: Optional workspace ID
        error: Optional error message
    """
    logger = get_logger("api.request")

    log_data = {
        "method": method,
        "path": path,
        "status_code": status_code,
        "duration_ms": round(duration_ms, 2),
        "request_id": request_id,
    }

    if user_id:
        log_data["user_id"] = user_id
    if workspace_id:
        log_data["workspace_id"] = workspace_id
    if error:
        log_data["error"] = error

    if status_code >= 500:
        logger.error("api_request", **log_data)
    elif status_code >= 400:
        logger.warning("api_request", **log_data)
    else:
        logger.info("api_request", **log_data)


def log_worker_task(
    task_name: str,
    status: str,
    duration_ms: float | None = None,
    result: dict | None = None,
    error: str | None = None,
) -> None:
    """
    Log Celery worker task execution.

    Args:
        task_name: Task name
        status: Task status (started, success, failed)
        duration_ms: Optional task duration
        result: Optional task result
        error: Optional error message
    """
    logger = get_logger("worker.task")

    log_data = {
        "task": task_name,
        "status": status,
    }

    if duration_ms:
        log_data["duration_ms"] = round(duration_ms, 2)
    if result:
        log_data["result"] = result
    if error:
        log_data["error"] = error

    if status == "failed":
        logger.error("worker_task", **log_data)
    else:
        logger.info("worker_task", **log_data)
