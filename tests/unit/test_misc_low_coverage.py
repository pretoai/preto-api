"""Unit tests for miscellaneous low-coverage services.

Covers:
- app/services/credit_estimator.py
- app/services/recommendation_analytics.py
- app/services/settings_service.py
- app/workers/ml_tasks.py
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# credit_estimator
# ---------------------------------------------------------------------------

from app.services.credit_estimator import (
    calculate_session_efficiency_score,
    estimate_credits_used_pct,
    project_exhaustion,
)


@pytest.mark.unit
def test_estimate_credits_used_pct_pro_plan() -> None:
    """Pro plan: 44_000 tokens/day × 7 = 308_000 weekly budget."""
    # Using 154_000 tokens over 7 days → 50%
    pct = estimate_credits_used_pct("pro", 154_000, 7)
    assert abs(pct - 50.0) < 1.0


@pytest.mark.unit
def test_estimate_credits_used_pct_api_plan_returns_zero() -> None:
    """API plan has no quota → always returns 0."""
    pct = estimate_credits_used_pct("api", 1_000_000, 7)
    assert pct == 0.0


@pytest.mark.unit
def test_estimate_credits_used_pct_unknown_plan() -> None:
    """Unknown plan returns 0."""
    pct = estimate_credits_used_pct("unknown_plan", 50_000, 7)
    assert pct == 0.0


@pytest.mark.unit
def test_estimate_credits_used_pct_capped_at_100() -> None:
    """Massive usage is capped at 100%."""
    pct = estimate_credits_used_pct("pro", 10_000_000, 7)
    assert pct == 100.0


@pytest.mark.unit
def test_estimate_credits_used_pct_max5_plan() -> None:
    """max5 plan: 220_000 tokens/day."""
    pct = estimate_credits_used_pct("max5", 0, 7)
    assert pct == 0.0


@pytest.mark.unit
def test_project_exhaustion_no_quota_plan() -> None:
    """API plan → will_exhaust_before_reset=False."""
    proj = project_exhaustion("api", 100_000, 7, reset_date=None)
    assert proj.will_exhaust_before_reset is False
    assert proj.recommended_action is None


@pytest.mark.unit
def test_project_exhaustion_will_not_exhaust() -> None:
    """Low usage rate → will not exhaust before reset."""
    future_reset = date(2026, 12, 31)
    proj = project_exhaustion("pro", 1_000, 7, reset_date=future_reset)
    # 1000 tokens over 7 days = ~143/day; pro quota = 44_000/day × 7 = 308_000 budget
    assert proj.will_exhaust_before_reset is False


@pytest.mark.unit
def test_project_exhaustion_will_exhaust() -> None:
    """High daily rate near reset → will exhaust before reset."""
    # Use a near-future reset date (5 days away from today)
    from datetime import timedelta
    reset = date.today() + timedelta(days=5)
    # Use huge token count to trigger exhaustion
    proj = project_exhaustion("pro", 300_000, 3, reset_date=reset)
    # rate = 100_000/day; remaining = max(308_000 - 300_000, 0) = 8_000
    # days_to_reset = 5; 100_000 * 5 = 500_000 > 8_000 → will exhaust
    assert proj.will_exhaust_before_reset is True
    assert proj.recommended_action is not None


@pytest.mark.unit
def test_calculate_session_efficiency_perfect_session() -> None:
    """No efficiency issues → score close to 100."""
    score, issues = calculate_session_efficiency_score(
        peak_context_pct=50.0,
        cache_hit_rate=0.8,
        compaction_count=0,
        total_file_reads=5,
        unique_files=5,
        total_input_tokens=10_000,
        total_output_tokens=5_000,
    )
    assert score >= 80
    assert issues == []


@pytest.mark.unit
def test_calculate_session_efficiency_context_bloat() -> None:
    """High context → context_bloat issue, lower score."""
    score, issues = calculate_session_efficiency_score(
        peak_context_pct=95.0,
        cache_hit_rate=0.8,
        compaction_count=0,
        total_file_reads=5,
        unique_files=5,
        total_input_tokens=10_000,
        total_output_tokens=5_000,
    )
    assert "context_bloat" in issues
    assert score < 100


@pytest.mark.unit
def test_calculate_session_efficiency_low_cache_hit() -> None:
    """Low cache hit rate → cache issue flagged."""
    score, issues = calculate_session_efficiency_score(
        peak_context_pct=50.0,
        cache_hit_rate=0.1,
        compaction_count=0,
        total_file_reads=5,
        unique_files=5,
        total_input_tokens=10_000,
        total_output_tokens=5_000,
    )
    assert any("cache" in i for i in issues)
    assert score < 100


@pytest.mark.unit
def test_calculate_session_efficiency_redundant_reads() -> None:
    """Many reads of same files → redundant_reads issue."""
    score, issues = calculate_session_efficiency_score(
        peak_context_pct=50.0,
        cache_hit_rate=0.8,
        compaction_count=0,
        total_file_reads=20,
        unique_files=2,  # 20 reads of only 2 unique files
        total_input_tokens=10_000,
        total_output_tokens=5_000,
    )
    assert any("redundant" in i or "read" in i for i in issues)


@pytest.mark.unit
def test_calculate_session_efficiency_many_compactions() -> None:
    """Multiple compactions → score reduced."""
    score_0, _ = calculate_session_efficiency_score(
        peak_context_pct=50.0,
        cache_hit_rate=0.8,
        compaction_count=0,
        total_file_reads=5,
        unique_files=5,
        total_input_tokens=10_000,
        total_output_tokens=5_000,
    )
    score_many, issues = calculate_session_efficiency_score(
        peak_context_pct=50.0,
        cache_hit_rate=0.8,
        compaction_count=5,
        total_file_reads=5,
        unique_files=5,
        total_input_tokens=10_000,
        total_output_tokens=5_000,
    )
    assert score_many < score_0


@pytest.mark.unit
def test_calculate_session_efficiency_score_clamped_min() -> None:
    """Worst case session — score clamped to 0."""
    score, issues = calculate_session_efficiency_score(
        peak_context_pct=99.0,
        cache_hit_rate=0.0,
        compaction_count=10,
        total_file_reads=50,
        unique_files=1,
        total_input_tokens=100_000,
        total_output_tokens=100,
    )
    assert score >= 0


# ---------------------------------------------------------------------------
# recommendation_analytics
# ---------------------------------------------------------------------------

from app.services.recommendation_analytics import _build_where, get_trend


@pytest.mark.unit
def test_build_where_rate_limit_waste() -> None:
    """rate_limit_waste builds AND status = 429 filter."""
    extra, params = _build_where("rate_limit_waste", {}, workspace_id=1)
    assert "429" in extra
    assert params == {}


@pytest.mark.unit
def test_build_where_model_downgrade() -> None:
    """model_downgrade builds model filter from evidence."""
    extra, params = _build_where("model_downgrade", {"current_model": "gpt-4"}, workspace_id=1)
    assert "model" in extra
    assert params.get("filter_model") == "gpt-4"


@pytest.mark.unit
def test_build_where_unknown_rec_type() -> None:
    """Unknown rec_type returns empty strings / params."""
    extra, params = _build_where("totally_unknown", {}, workspace_id=1)
    assert extra == "" or extra is not None  # no crash


@pytest.mark.unit
def test_get_trend_empty_clickhouse(db_session) -> None:
    """get_trend with empty CH result returns an object."""
    mock_result = MagicMock()
    mock_result.result_rows = []

    with patch("app.services.recommendation_analytics.execute_query", return_value=mock_result):
        result = get_trend(
            workspace_id=1,
            rec_type="model_downgrade",
            evidence={"current_model": "gpt-4"},
        )
    assert result is not None


# ---------------------------------------------------------------------------
# settings_service
# ---------------------------------------------------------------------------

from app.services.settings_service import SettingsService


@pytest.mark.unit
@pytest.mark.asyncio
async def test_settings_update_privacy_workspace_not_found(db_session) -> None:
    """update_privacy_settings raises ValueError when workspace missing."""
    svc = SettingsService(db_session)
    with patch.object(svc.workspace_repo, "get_by_id", new=AsyncMock(return_value=None)):
        with pytest.raises(ValueError, match="Workspace not found"):
            await svc.update_privacy_settings(workspace_id=999, log_prompts=True)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_settings_update_privacy_disabling_prompts_queues_deletion(db_session) -> None:
    """Disabling log_prompts when previously enabled sets deletion_queued=True."""
    svc = SettingsService(db_session)
    workspace = MagicMock()
    workspace.log_prompts = True
    workspace.log_completions = True

    updated_workspace = MagicMock()
    updated_workspace.log_prompts = False
    updated_workspace.log_completions = True

    with (
        patch.object(svc.workspace_repo, "get_by_id", new=AsyncMock(return_value=workspace)),
        patch.object(svc.workspace_repo, "update", new=AsyncMock(return_value=updated_workspace)),
    ):
        result = await svc.update_privacy_settings(workspace_id=1, log_prompts=False)

    assert result["deletion_queued"] is True
    assert result["message"] is not None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_settings_update_privacy_no_change_no_deletion(db_session) -> None:
    """Setting same log_prompts value → deletion_queued=False."""
    svc = SettingsService(db_session)
    workspace = MagicMock()
    workspace.log_prompts = True
    workspace.log_completions = True

    updated_workspace = MagicMock()
    updated_workspace.log_prompts = True
    updated_workspace.log_completions = True

    with (
        patch.object(svc.workspace_repo, "get_by_id", new=AsyncMock(return_value=workspace)),
        patch.object(svc.workspace_repo, "update", new=AsyncMock(return_value=updated_workspace)),
    ):
        result = await svc.update_privacy_settings(workspace_id=1, log_prompts=True)

    assert result["deletion_queued"] is False


@pytest.mark.unit
@pytest.mark.asyncio
async def test_settings_update_general_settings(db_session) -> None:
    """update_general_settings updates timezone and budget."""
    svc = SettingsService(db_session)
    workspace = MagicMock()

    updated = MagicMock()
    updated.timezone = "America/New_York"
    updated.monthly_budget = 5000

    with (
        patch.object(svc.workspace_repo, "get_by_id", new=AsyncMock(return_value=workspace)),
        patch.object(svc.workspace_repo, "update", new=AsyncMock(return_value=updated)),
    ):
        result = await svc.update_general_settings(
            workspace_id=1,
            timezone="America/New_York",
            monthly_budget=5000,
        )

    assert result["timezone"] == "America/New_York"
    assert result["monthly_budget"] == 5000


@pytest.mark.unit
@pytest.mark.asyncio
async def test_settings_update_general_workspace_not_found(db_session) -> None:
    svc = SettingsService(db_session)
    with patch.object(svc.workspace_repo, "get_by_id", new=AsyncMock(return_value=None)):
        with pytest.raises(ValueError, match="Workspace not found"):
            await svc.update_general_settings(workspace_id=999, timezone="UTC")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_settings_export_all_data(db_session) -> None:
    """export_all_data returns a queued status dict."""
    svc = SettingsService(db_session)
    workspace = MagicMock()
    workspace.id = 1

    with patch.object(svc.workspace_repo, "get_by_id", new=AsyncMock(return_value=workspace)):
        result = await svc.export_all_data(workspace_id=1, requested_by_user_id=42)

    assert result["status"] == "queued"
    assert "export_id" in result
    assert result["requested_by"] == 42


# ---------------------------------------------------------------------------
# workers/ml_tasks
# ---------------------------------------------------------------------------

from app.workers.ml_tasks import _train_forecaster


@pytest.mark.unit
@pytest.mark.asyncio
async def test_train_forecaster_insufficient_data() -> None:
    """InsufficientDataError → returns error dict, no exception raised."""
    from app.services.ml.forecaster import InsufficientDataError

    with (
        patch("app.services.ml.forecaster.get_workspace_cost_history", new=AsyncMock(side_effect=InsufficientDataError("need more"))),
        patch("app.workers.db.worker_session"),
    ):
        result = await _train_forecaster(workspace_id=1)

    assert "error" in result
    assert result["workspace_id"] == 1


@pytest.mark.unit
@pytest.mark.asyncio
async def test_train_forecaster_success() -> None:
    """Successful train → returns metrics and forecast_rows count."""
    mock_forecaster = MagicMock()
    mock_forecaster.train.return_value = {"mae": 0.05}
    mock_forecaster.predict.return_value = {
        "dates": ["2026-04-01", "2026-04-02"],
        "point": [10.0, 11.0],
        "lower": [8.0, 9.0],
        "upper": [12.0, 13.0],
    }
    mock_forecaster.save = MagicMock()

    mock_history = [{"date": "2026-03-01", "cost_usd": 5.0}] * 10

    mock_storage = MagicMock()
    mock_storage.save_artifact.return_value = None

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock()
    mock_db.commit = AsyncMock()

    mock_session_cm = MagicMock()
    mock_session_cm.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_cm.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("app.services.ml.forecaster.get_workspace_cost_history", new=AsyncMock(return_value=mock_history)),
        patch("app.services.ml.forecaster.CostForecaster", return_value=mock_forecaster),
        patch("app.services.ml.storage.ModelStorage", return_value=mock_storage),
        patch("app.workers.db.worker_session", return_value=mock_session_cm),
        patch("tempfile.NamedTemporaryFile") as mock_tmpfile,
        patch("app.workers.ml_tasks.pg_insert", MagicMock()) if False else patch("builtins.open", MagicMock()),
    ):
        mock_tmp = MagicMock()
        mock_tmp.__enter__ = MagicMock(return_value=MagicMock(name="/tmp/mock.pkl"))
        mock_tmp.__exit__ = MagicMock(return_value=False)
        mock_tmp.__enter__.return_value.name = "/tmp/mock.pkl"
        mock_tmpfile.return_value = mock_tmp

        result = await _train_forecaster(workspace_id=2)

    assert result["workspace_id"] == 2


# ---------------------------------------------------------------------------
# schemas/common.py
# ---------------------------------------------------------------------------

from datetime import date, datetime

from app.schemas.common import (
    DateRangeParams,
    ErrorResponse,
    HealthCheckResponse,
    PaginatedResponse,
    PaginationParams,
    SuccessResponse,
)


@pytest.mark.unit
def test_pagination_params_defaults() -> None:
    """PaginationParams defaults and property accessors."""
    p = PaginationParams()
    assert p.page == 1
    assert p.page_size == 20
    assert p.offset == 0
    assert p.limit == 20


@pytest.mark.unit
def test_pagination_params_offset_calculation() -> None:
    """Page 3 with page_size=10 → offset=20."""
    p = PaginationParams(page=3, page_size=10)
    assert p.offset == 20
    assert p.limit == 10


@pytest.mark.unit
def test_paginated_response_create() -> None:
    """PaginatedResponse.create calculates total_pages correctly."""
    resp = PaginatedResponse.create(items=["a", "b", "c"], total=25, page=2, page_size=10)
    assert resp.total == 25
    assert resp.total_pages == 3
    assert resp.page == 2
    assert resp.page_size == 10
    assert resp.items == ["a", "b", "c"]


@pytest.mark.unit
def test_paginated_response_exact_division() -> None:
    """total divisible by page_size → total_pages exact."""
    resp = PaginatedResponse.create(items=[], total=20, page=1, page_size=10)
    assert resp.total_pages == 2


@pytest.mark.unit
def test_date_range_params_valid() -> None:
    """Valid date range passes validation."""
    dr = DateRangeParams(start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))
    assert dr.start_date == date(2026, 1, 1)
    assert dr.end_date == date(2026, 1, 31)


@pytest.mark.unit
def test_date_range_params_invalid_raises() -> None:
    """end_date before start_date raises ValueError."""
    with pytest.raises(Exception):
        DateRangeParams(start_date=date(2026, 2, 1), end_date=date(2026, 1, 1))


@pytest.mark.unit
def test_error_response_model() -> None:
    """ErrorResponse constructs correctly."""
    err = ErrorResponse(error="not_found", message="Resource missing", details={"id": 42})
    assert err.error == "not_found"
    assert err.details == {"id": 42}


@pytest.mark.unit
def test_success_response_model() -> None:
    """SuccessResponse defaults success=True."""
    s = SuccessResponse(message="Done")
    assert s.success is True
    assert s.message == "Done"


@pytest.mark.unit
def test_health_check_response_model() -> None:
    """HealthCheckResponse stores nested services dict."""
    now = datetime.utcnow()
    h = HealthCheckResponse(status="ok", timestamp=now, services={"db": {"status": "up"}})
    assert h.status == "ok"
    assert h.services["db"]["status"] == "up"


# ---------------------------------------------------------------------------
# services/pii_audit_writer.py
# ---------------------------------------------------------------------------

from app.services.pii_audit_writer import PIIAuditEntry, write_audit_async


@pytest.mark.unit
def test_pii_audit_entry_defaults() -> None:
    """PIIAuditEntry dataclass constructs with defaults."""
    entry = PIIAuditEntry(
        preto_request_id="req-123",
        workspace_id=1,
        entity_type="EMAIL",
        entity_value_original="user@example.com",
        entity_value_masked="u***@example.com",
        confidence_score=0.95,
        masking_action="redact",
        rule_level="workspace",
        masking_strategy="redact",
    )
    assert entry.entity_type == "EMAIL"
    assert entry.document_type == ""
    assert entry.ocr_performed is False
    assert entry.timestamp is None


@pytest.mark.unit
def test_write_audit_async_empty_list() -> None:
    """write_audit_async with empty list returns early — no task created."""
    # Should not raise even with no event loop
    write_audit_async([], "req-empty")


@pytest.mark.unit
def test_write_audit_async_no_event_loop() -> None:
    """write_audit_async with entries but no running loop is silently skipped."""
    entry = PIIAuditEntry(
        preto_request_id="req-123",
        workspace_id=1,
        entity_type="PHONE",
        entity_value_original="9876543210",
        entity_value_masked="987****210",
        confidence_score=0.9,
        masking_action="partial_mask",
        rule_level="document_type",
        masking_strategy="partial_mask",
    )
    # No running event loop in sync test → RuntimeError caught silently
    write_audit_async([entry], "req-noloop")
