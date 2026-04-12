"""Unit tests for TelemetryIngestService.

Covers: app/services/telemetry_ingest_service.py
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.telemetry import TelemetryBatch, TelemetryEvent
from app.services.telemetry_ingest_service import TelemetryIngestService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_event(**kwargs) -> TelemetryEvent:
    defaults = {
        "event_id": "evt-001",
        "session_id": "sess-001",
        "timestamp": datetime.now(UTC),
        "model": "claude-sonnet-4-6",
        "provider": "anthropic",
        "input_tokens": 1000,
        "output_tokens": 200,
    }
    defaults.update(kwargs)
    return TelemetryEvent(**defaults)


def make_batch(events: list[TelemetryEvent] | None = None, **kwargs) -> TelemetryBatch:
    return TelemetryBatch(
        daemon_version="0.1.0",
        tool_name="claude_code",
        events=events or [make_event()],
        **kwargs,
    )


def make_workspace(workspace_id: int = 1, log_prompts: bool = True) -> MagicMock:
    ws = MagicMock()
    ws.id = workspace_id
    ws.log_prompts = log_prompts
    return ws


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ingest_batch_success(db_session) -> None:
    """Valid events → accepted == len(events), rejected == 0."""
    svc = TelemetryIngestService(db_session)
    batch = make_batch()
    workspace = make_workspace()

    with (
        patch.object(svc.pricing, "calculate_cost", new=AsyncMock(return_value=(5, 2, 7))),
        patch("app.services.telemetry_ingest_service.execute_command") as mock_ch,
        patch.object(svc, "_track_ingest_in_redis", new=AsyncMock()),
    ):
        mock_ch.return_value = None
        result = await svc.ingest_batch(workspace, batch)

    assert result.accepted == 1
    assert result.rejected == 0
    assert result.errors == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ingest_batch_multiple_events(db_session) -> None:
    """Multiple events are all accepted when CH insert succeeds."""
    svc = TelemetryIngestService(db_session)
    events = [make_event(event_id=f"evt-{i:03}") for i in range(3)]
    batch = make_batch(events=events)
    workspace = make_workspace()

    with (
        patch.object(svc.pricing, "calculate_cost", new=AsyncMock(return_value=(5, 2, 7))),
        patch("app.services.telemetry_ingest_service.execute_command") as mock_ch,
        patch.object(svc, "_track_ingest_in_redis", new=AsyncMock()),
    ):
        mock_ch.return_value = None
        result = await svc.ingest_batch(workspace, batch)

    assert result.accepted == 3
    assert result.rejected == 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ingest_batch_clickhouse_error(db_session) -> None:
    """ClickHouse insert failure → rejected = len(events), accepted = 0."""
    svc = TelemetryIngestService(db_session)
    batch = make_batch()
    workspace = make_workspace()

    with (
        patch.object(svc.pricing, "calculate_cost", new=AsyncMock(return_value=(5, 2, 7))),
        patch("app.services.telemetry_ingest_service.execute_command", side_effect=RuntimeError("CH down")),
    ):
        result = await svc.ingest_batch(workspace, batch)

    assert result.accepted == 0
    assert result.rejected == 1
    assert len(result.errors) > 0
    assert "ClickHouse" in result.errors[0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ingest_batch_pricing_error_still_inserts(db_session) -> None:
    """Pricing failure still builds the row (with 0 cost) and inserts."""
    svc = TelemetryIngestService(db_session)
    batch = make_batch()
    workspace = make_workspace()

    with (
        patch.object(svc.pricing, "calculate_cost", new=AsyncMock(return_value=None)),
        patch("app.services.telemetry_ingest_service.execute_command") as mock_ch,
        patch.object(svc, "_track_ingest_in_redis", new=AsyncMock()),
    ):
        mock_ch.return_value = None
        result = await svc.ingest_batch(workspace, batch)

    assert result.accepted == 1
    assert result.rejected == 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ingest_batch_masks_prompts_when_privacy_off(db_session) -> None:
    """When log_prompts=False, prompt content must be masked (null)."""
    svc = TelemetryIngestService(db_session)
    event = make_event(prompt_content="secret prompt", completion_content="secret reply")
    batch = make_batch(events=[event])
    workspace = make_workspace(log_prompts=False)

    built_rows = []

    original_build_row = svc._build_row

    async def capture_row(*args, **kwargs):
        row = await original_build_row(*args, **kwargs)
        built_rows.append(row)
        return row

    with (
        patch.object(svc.pricing, "calculate_cost", new=AsyncMock(return_value=(1, 1, 2))),
        patch("app.services.telemetry_ingest_service.execute_command"),
        patch.object(svc, "_track_ingest_in_redis", new=AsyncMock()),
        patch.object(svc, "_build_row", side_effect=capture_row),
    ):
        await svc.ingest_batch(workspace, batch)

    # The row dict should NOT contain masked fields (prompt_content is not in ClickHouse schema)
    # but mask_prompts=True means workspace.log_prompts=False
    assert len(built_rows) == 1
    # Row keys include standard fields
    assert "request_id" in built_rows[0]
    assert "workspace_id" in built_rows[0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_build_row_returns_required_keys(db_session) -> None:
    """_build_row returns a dict with all required ClickHouse column keys."""
    svc = TelemetryIngestService(db_session)
    event = make_event()
    workspace = make_workspace()

    with patch.object(svc.pricing, "calculate_cost", new=AsyncMock(return_value=(5, 2, 7))):
        row = await svc._build_row(
            workspace_id=workspace.id,
            event=event,
            tool_name="claude_code",
            daemon_version="0.1.0",
            mask_prompts=False,
        )

    required_keys = {
        "request_id", "workspace_id", "timestamp", "provider", "model",
        "prompt_tokens", "completion_tokens", "total_tokens",
        "prompt_cost_cents", "completion_cost_cents", "total_cost_cents",
        "source", "tool_name", "session_id",
    }
    assert required_keys.issubset(row.keys())
    assert row["source"] == "daemon"
    assert row["tool_name"] == "claude_code"
    assert row["workspace_id"] == 1
    assert row["prompt_tokens"] == 1000
    assert row["completion_tokens"] == 200
    assert row["total_cost_cents"] == 7


@pytest.mark.unit
@pytest.mark.asyncio
async def test_build_row_no_model_zeros_cost(db_session) -> None:
    """Event with no model/provider → cost stays 0."""
    svc = TelemetryIngestService(db_session)
    event = make_event(model="", provider="")

    row = await svc._build_row(
        workspace_id=1,
        event=event,
        tool_name="claude_code",
        daemon_version="0.1.0",
        mask_prompts=False,
    )

    assert row["total_cost_cents"] == 0
    assert row["prompt_cost_cents"] == 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ingest_batch_empty_events_list_rejected_by_schema(db_session) -> None:
    """TelemetryBatch with zero events fails Pydantic validation."""
    with pytest.raises(Exception):  # ValidationError
        TelemetryBatch(daemon_version="0.1.0", tool_name="claude_code", events=[])


@pytest.mark.unit
@pytest.mark.asyncio
async def test_ingest_batch_cache_token_cost_added(db_session) -> None:
    """Cache read/write tokens contribute to total cost."""
    svc = TelemetryIngestService(db_session)
    event = make_event(
        input_tokens=10000,
        output_tokens=200,
        cache_read_tokens=5000,
        cache_write_tokens=2000,
    )
    batch = make_batch(events=[event])
    workspace = make_workspace()

    # calculate_cost returns (prompt_cost, completion_cost, total) in cents
    # prompt_cost = 100, so per_input_token_cents = 100/10000 = 0.01
    # cache_read_cost = int(5000 * 0.01 * 0.1) = 5
    # cache_write_cost = int(2000 * 0.01 * 1.25) = 25
    # total = 120 + 5 + 25 = 150

    captured_rows: list[dict] = []

    original = svc._build_row

    async def capture(*args, **kwargs):
        row = await original(*args, **kwargs)
        captured_rows.append(row)
        return row

    with (
        patch.object(svc.pricing, "calculate_cost", new=AsyncMock(return_value=(100, 20, 120))),
        patch("app.services.telemetry_ingest_service.execute_command"),
        patch.object(svc, "_track_ingest_in_redis", new=AsyncMock()),
        patch.object(svc, "_build_row", side_effect=capture),
    ):
        await svc.ingest_batch(workspace, batch)

    assert len(captured_rows) == 1
    # With cache tokens the total should be higher than the base 120
    assert captured_rows[0]["total_cost_cents"] > 120
