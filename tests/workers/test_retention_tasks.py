"""
Worker tests for Celery data retention / cleanup task.

Tests call _cleanup_old_data() directly (skipping Celery broker).
ClickHouse client and PostgreSQL session are mocked to prevent real DB connections.

Covers:
- cleanup_old_data_task runs without error
- ClickHouse DELETE is executed for old logs
- Expired invites are deleted from PostgreSQL
- Old alert events are pruned from PostgreSQL
- Returned stats dict has expected keys
- ClickHouse failure is propagated (hard failure)
- Correct cutoff date is used based on data_retention_days setting
"""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_pg_result(rowcount: int = 0) -> MagicMock:
    """Build a mock SQLAlchemy execute result with a given rowcount."""
    result = MagicMock()
    result.rowcount = rowcount
    return result


def _make_mock_session(side_effects: list[MagicMock]) -> AsyncMock:
    """Build a mock AsyncSession with execute side_effects."""
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(side_effect=side_effects)
    mock_db.commit = AsyncMock()
    return mock_db


@asynccontextmanager
async def _fake_worker_session_factory(mock_db: AsyncMock):
    """Create a fake worker_session context manager yielding mock_db."""
    yield mock_db


# ---------------------------------------------------------------------------
# TC-WRK-RET-001: cleanup_old_data_task returns expected stats dict
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_old_data_returns_stats() -> None:
    """TC-WRK-RET-001: _cleanup_old_data returns dict with all expected keys."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.return_value = None

    mock_db = _make_mock_session([
        make_pg_result(rowcount=5),   # expired invites
        make_pg_result(rowcount=120), # old alert events
    ])

    @asynccontextmanager
    async def fake_session():
        yield mock_db

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ):
        result = await _cleanup_old_data()

    assert isinstance(result, dict)
    assert "clickhouse_logs_cutoff" in result
    assert "expired_invites_deleted" in result
    assert "old_alerts_deleted" in result
    assert "processed_at" in result


# ---------------------------------------------------------------------------
# TC-WRK-RET-002: ClickHouse DELETE is called with correct table and param
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_calls_clickhouse_delete() -> None:
    """TC-WRK-RET-002: ClickHouse execute() is called once to delete old log rows."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.return_value = None

    mock_db = _make_mock_session([make_pg_result(0), make_pg_result(0)])

    @asynccontextmanager
    async def fake_session():
        yield mock_db

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ):
        await _cleanup_old_data()

    mock_ch.execute.assert_called_once()
    call_args = mock_ch.execute.call_args
    # First positional arg is the SQL string
    sql = call_args[0][0]
    assert "llm_requests" in sql
    assert "DELETE" in sql.upper()
    assert "timestamp" in sql


# ---------------------------------------------------------------------------
# TC-WRK-RET-003: Expired invites are deleted from PostgreSQL
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_deletes_expired_invites() -> None:
    """TC-WRK-RET-003: The cleanup task deletes expired invites from PostgreSQL."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.return_value = None

    mock_db = _make_mock_session([
        make_pg_result(rowcount=3),  # invites deleted
        make_pg_result(rowcount=0),  # alert events
    ])

    @asynccontextmanager
    async def fake_session():
        yield mock_db

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ):
        result = await _cleanup_old_data()

    assert result["expired_invites_deleted"] == 3


# ---------------------------------------------------------------------------
# TC-WRK-RET-004: Old alert events are pruned from PostgreSQL
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_prunes_old_alert_events() -> None:
    """TC-WRK-RET-004: The cleanup task prunes excess alert_events (> 1000 per workspace)."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.return_value = None

    mock_db = _make_mock_session([
        make_pg_result(rowcount=0),   # invites
        make_pg_result(rowcount=250), # alert events pruned
    ])

    @asynccontextmanager
    async def fake_session():
        yield mock_db

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ):
        result = await _cleanup_old_data()

    assert result["old_alerts_deleted"] == 250


# ---------------------------------------------------------------------------
# TC-WRK-RET-005: processed_at timestamp is present and recent
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_processed_at_is_recent() -> None:
    """TC-WRK-RET-005: processed_at in returned stats is a recent UTC ISO timestamp."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.return_value = None

    mock_db = _make_mock_session([make_pg_result(0), make_pg_result(0)])

    @asynccontextmanager
    async def fake_session():
        yield mock_db

    before = datetime.now(UTC)

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ):
        result = await _cleanup_old_data()

    after = datetime.now(UTC)

    # processed_at should be parseable and within our test window
    processed_at = datetime.fromisoformat(result["processed_at"])
    assert processed_at >= before
    assert processed_at <= after


# ---------------------------------------------------------------------------
# TC-WRK-RET-006: Cutoff date respects data_retention_days setting
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_uses_retention_days_setting() -> None:
    """TC-WRK-RET-006: ClickHouse cutoff date is retention_days before now."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.return_value = None

    mock_db = _make_mock_session([make_pg_result(0), make_pg_result(0)])

    @asynccontextmanager
    async def fake_session():
        yield mock_db

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ), patch(
        "app.workers.tasks.retention_task.settings",
        data_retention_days=30,
        database_url="sqlite+aiosqlite:///:memory:",
    ):
        result = await _cleanup_old_data()

    # Parse the cutoff and verify it's approximately 30 days ago
    cutoff = datetime.fromisoformat(result["clickhouse_logs_cutoff"])
    expected_cutoff = datetime.now(UTC) - timedelta(days=30)
    # Allow ±5 seconds for test execution time
    assert abs((cutoff - expected_cutoff).total_seconds()) < 5


# ---------------------------------------------------------------------------
# TC-WRK-RET-007: ClickHouse failure propagates as exception
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_propagates_clickhouse_error() -> None:
    """TC-WRK-RET-007: If ClickHouse raises, _cleanup_old_data propagates the exception."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.side_effect = RuntimeError("ClickHouse connection refused")

    mock_db = _make_mock_session([make_pg_result(0), make_pg_result(0)])

    @asynccontextmanager
    async def fake_session():
        yield mock_db

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ):
        with pytest.raises(RuntimeError, match="ClickHouse connection refused"):
            await _cleanup_old_data()


# ---------------------------------------------------------------------------
# TC-WRK-RET-008: worker_session is used (engine disposal is implicit)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_uses_worker_session() -> None:
    """TC-WRK-RET-008: worker_session context manager is used for DB access."""
    from app.workers.tasks.retention_task import _cleanup_old_data

    mock_ch = MagicMock()
    mock_ch.execute.return_value = None

    mock_db = _make_mock_session([make_pg_result(0), make_pg_result(0)])
    session_entered = False

    @asynccontextmanager
    async def fake_session():
        nonlocal session_entered
        session_entered = True
        yield mock_db

    with patch(
        "app.workers.tasks.retention_task.get_clickhouse_client",
        return_value=mock_ch,
    ), patch(
        "app.workers.tasks.retention_task.worker_session",
        fake_session,
    ):
        await _cleanup_old_data()

    assert session_entered, "worker_session context manager should have been entered"
    mock_db.commit.assert_awaited_once()
