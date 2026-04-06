"""Unit tests for routing fields in LogService.

Verifies that log_service correctly parses and returns routing columns
(model_requested, model_routed, routing_applied, routing_reason, routing_confidence)
from ClickHouse query results.
"""

from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from app.services.log_service import LogService

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_log_row(*, routing_applied: bool = False) -> tuple:
    """Build a single ClickHouse result row for get_request_logs."""
    base = (
        "req_001",                          # request_id
        datetime(2026, 3, 20, 10, 0, 0),    # timestamp
        "gpt-4",                            # model
        "chat",                             # feature
        "user_42",                          # end_user_id
        "",                                 # prompt (empty string placeholder)
        "",                                 # completion
        120,                                # prompt_tokens
        80,                                 # completion_tokens
        200,                                # total_tokens
        54,                                 # total_cost_cents
        200,                                # status
        350,                                # latency_ms
        "",                                 # metadata
    )
    if routing_applied:
        return base + (
            "gpt-4",       # model_requested
            "gpt-4o-mini", # model_routed
            1,             # routing_applied (ClickHouse UInt8)
            "rule:simple", # routing_reason
            0.92,          # routing_confidence
            0,             # thinking_tokens
            1,             # has_trace_data
        )
    return base + ("", "", 0, "", 0.0, 0, 0)


def _make_detail_row(*, routing_applied: bool = False) -> tuple:
    """Build a single ClickHouse result row for get_request_log_detail."""
    base = (
        "req_001",
        datetime(2026, 3, 20, 10, 0, 0),
        "gpt-4",
        "chat",
        "user_42",
        "",
        "",
        120,
        80,
        200,
        54,
        200,
        350,
        "",
        "openai",       # provider
        "",             # provider_request_id
    )
    if routing_applied:
        return base + ("gpt-4", "gpt-4o-mini", 1, "rule:simple", 0.92, 0)
    return base + ("", "", 0, "", 0.0, 0)


def _mock_workspace(*, privacy: bool = True) -> MagicMock:
    ws = MagicMock()
    ws.id = 1
    ws.log_prompts_and_completions = privacy
    return ws


# ---------------------------------------------------------------------------
# get_request_logs — routing fields
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_request_logs_includes_routing_fields_when_routed():
    """Routed request should populate all routing fields in the response dict."""
    mock_ch = MagicMock()

    # Count query result
    mock_count = MagicMock()
    mock_count.row_count = 1
    mock_count.first_row = [1]

    # Rows query result
    mock_rows = MagicMock()
    mock_rows.result_rows = [_make_log_row(routing_applied=True)]

    mock_ch.query.side_effect = [mock_count, mock_rows]

    with patch("app.services.log_service.get_clickhouse_client", return_value=mock_ch):
        service = LogService(db=MagicMock())
        logs, total = await service.get_request_logs(
            workspace=_mock_workspace(),
            start_date=datetime(2026, 3, 1),
            end_date=datetime(2026, 3, 31),
        )

    assert total == 1
    log = logs[0]
    assert log["model_requested"] == "gpt-4"
    assert log["model_routed"] == "gpt-4o-mini"
    assert log["routing_applied"] is True
    assert log["routing_reason"] == "rule:simple"
    assert log["routing_confidence"] == pytest.approx(0.92)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_request_logs_routing_fields_null_when_not_routed():
    """Non-routed request should have routing_applied=False and None fields."""
    mock_ch = MagicMock()
    mock_count = MagicMock()
    mock_count.row_count = 1
    mock_count.first_row = [1]

    mock_rows = MagicMock()
    mock_rows.result_rows = [_make_log_row(routing_applied=False)]

    mock_ch.query.side_effect = [mock_count, mock_rows]

    with patch("app.services.log_service.get_clickhouse_client", return_value=mock_ch):
        service = LogService(db=MagicMock())
        logs, _ = await service.get_request_logs(
            workspace=_mock_workspace(),
            start_date=datetime(2026, 3, 1),
            end_date=datetime(2026, 3, 31),
        )

    log = logs[0]
    assert log["model_requested"] is None
    assert log["model_routed"] is None
    assert log["routing_applied"] is False
    assert log["routing_reason"] is None
    assert log["routing_confidence"] is None


# ---------------------------------------------------------------------------
# get_request_log_detail — routing fields
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_request_log_detail_includes_routing_fields():
    """Detail endpoint should include routing fields when present."""
    mock_ch = MagicMock()
    mock_result = MagicMock()
    mock_result.row_count = 1
    mock_result.first_row = _make_detail_row(routing_applied=True)
    mock_ch.query.return_value = mock_result

    with patch("app.services.log_service.get_clickhouse_client", return_value=mock_ch):
        service = LogService(db=MagicMock())
        detail = await service.get_request_log_detail(
            workspace=_mock_workspace(),
            request_id="req_001",
        )

    assert detail is not None
    assert detail["model_requested"] == "gpt-4"
    assert detail["model_routed"] == "gpt-4o-mini"
    assert detail["routing_applied"] is True
    assert detail["routing_reason"] == "rule:simple"
    assert detail["routing_confidence"] == pytest.approx(0.92)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_request_log_detail_routing_null_when_not_routed():
    """Detail endpoint should have null routing fields when not routed."""
    mock_ch = MagicMock()
    mock_result = MagicMock()
    mock_result.row_count = 1
    mock_result.first_row = _make_detail_row(routing_applied=False)
    mock_ch.query.return_value = mock_result

    with patch("app.services.log_service.get_clickhouse_client", return_value=mock_ch):
        service = LogService(db=MagicMock())
        detail = await service.get_request_log_detail(
            workspace=_mock_workspace(),
            request_id="req_001",
        )

    assert detail is not None
    assert detail["routing_applied"] is False
    assert detail["model_requested"] is None
    assert detail["model_routed"] is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_request_log_detail_not_found():
    """Detail endpoint should return None when request not found."""
    mock_ch = MagicMock()
    mock_result = MagicMock()
    mock_result.row_count = 0
    mock_ch.query.return_value = mock_result

    with patch("app.services.log_service.get_clickhouse_client", return_value=mock_ch):
        service = LogService(db=MagicMock())
        detail = await service.get_request_log_detail(
            workspace=_mock_workspace(),
            request_id="req_nonexistent",
        )

    assert detail is None
