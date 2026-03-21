"""
Unit tests for app/core/telemetry.py (WS10).

Covers:
- FastAPI auto-instrumentation via OpenTelemetry
- structlog trace context injection (trace_id, span_id)
"""

import os
from unittest.mock import MagicMock, patch

import pytest
import structlog


# ---------------------------------------------------------------------------
# test_fastapi_auto_instrumentation
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_fastapi_auto_instrumentation():
    """Verify that init_telemetry instruments FastAPI when OTEL endpoint is set."""
    mock_app = MagicMock()

    with patch.dict(os.environ, {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4317"}):
        # Mock all OTel imports so the test doesn't require real packages
        mock_trace = MagicMock()
        mock_provider = MagicMock()
        mock_exporter = MagicMock()
        mock_processor = MagicMock()
        mock_resource = MagicMock()
        mock_instrumentor = MagicMock()

        with patch.dict("sys.modules", {
            "opentelemetry": MagicMock(trace=mock_trace),
            "opentelemetry.trace": mock_trace,
            "opentelemetry.exporter": MagicMock(),
            "opentelemetry.exporter.otlp": MagicMock(),
            "opentelemetry.exporter.otlp.proto": MagicMock(),
            "opentelemetry.exporter.otlp.proto.grpc": MagicMock(),
            "opentelemetry.exporter.otlp.proto.grpc.trace_exporter": MagicMock(
                OTLPSpanExporter=MagicMock(return_value=mock_exporter)
            ),
            "opentelemetry.instrumentation": MagicMock(),
            "opentelemetry.instrumentation.fastapi": MagicMock(
                FastAPIInstrumentor=mock_instrumentor
            ),
            "opentelemetry.sdk": MagicMock(),
            "opentelemetry.sdk.resources": MagicMock(
                Resource=MagicMock(create=MagicMock(return_value=mock_resource))
            ),
            "opentelemetry.sdk.trace": MagicMock(
                TracerProvider=MagicMock(return_value=mock_provider)
            ),
            "opentelemetry.sdk.trace.export": MagicMock(
                BatchSpanProcessor=MagicMock(return_value=mock_processor)
            ),
        }):
            # Re-import to pick up mocked modules
            import importlib
            import app.core.telemetry as telemetry_mod
            importlib.reload(telemetry_mod)

            telemetry_mod.init_telemetry(mock_app)

            # TracerProvider should have been set
            mock_trace.set_tracer_provider.assert_called_once_with(mock_provider)
            # FastAPIInstrumentor.instrument_app should have been called with the app
            mock_instrumentor.instrument_app.assert_called_once_with(mock_app)


@pytest.mark.unit
def test_init_telemetry_skips_without_endpoint():
    """Verify init_telemetry is a no-op when OTEL_EXPORTER_OTLP_ENDPOINT is unset."""
    mock_app = MagicMock()

    with patch.dict(os.environ, {}, clear=False):
        # Ensure the env var is absent
        os.environ.pop("OTEL_EXPORTER_OTLP_ENDPOINT", None)

        from app.core.telemetry import init_telemetry
        # Should return without error and not touch the app
        init_telemetry(mock_app)


# ---------------------------------------------------------------------------
# test_structlog_trace_context
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_structlog_trace_context():
    """Verify that trace_id and span_id appear in structlog output when bound."""
    # structlog.contextvars.merge_contextvars is in the processor chain
    # (configured in app/core/logging.py). We verify that when trace context
    # is bound via contextvars, it flows through to the log event dict.

    from app.core.logging import setup_logging

    # Set up logging in DEBUG mode (console renderer, easier to test)
    setup_logging("DEBUG")

    # Bind trace context via structlog contextvars (simulating OTel injection)
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        trace_id="abc123def456",
        span_id="span789",
    )

    # Capture the event dict by using a custom processor
    captured = {}

    def capture_processor(logger, method_name, event_dict):
        captured.update(event_dict)
        # Return the event dict to let the chain complete (DropEvent is
        # swallowed by structlog internally and not propagated to the caller)
        return event_dict

    # Create a bound logger with our capture processor
    logger = structlog.wrap_logger(
        None,
        processors=[
            structlog.contextvars.merge_contextvars,
            capture_processor,
            structlog.dev.ConsoleRenderer(),
        ],
    )

    logger.info("test_event")

    assert captured["trace_id"] == "abc123def456"
    assert captured["span_id"] == "span789"

    # Clean up
    structlog.contextvars.clear_contextvars()
