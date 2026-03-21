"""Unit tests for RecommendationEngine Rules 7-15.

All external dependencies are mocked:
- app.core.clickhouse.execute_query
"""

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.core.constants import RecommendationType
from app.services.recommendation_engine import RecommendationEngine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_ch_result(rows: list) -> MagicMock:
    """Build a fake ClickHouse query result."""
    result = MagicMock()
    result.row_count = len(rows)
    result.result_rows = rows
    result.first_row = rows[0] if rows else []
    return result


WORKSPACE_ID = 42
START_DATE = date(2026, 3, 11)
END_DATE = date(2026, 3, 18)
LOOKBACK_DAYS = 7


# ---------------------------------------------------------------------------
# Rule 7: _detect_retry_storms
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_retry_storms_fires() -> None:
    """High retry rate on a model should produce a RETRY_STORM recommendation."""
    # model, total_requests, retry_requests, total_cost
    rows = [["gpt-4o", 100, 25, 50000]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_retry_storms(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.RETRY_STORM.value
    assert rec["evidence"]["model"] == "gpt-4o"
    assert rec["evidence"]["retry_rate"] == 25.0
    assert rec["evidence"]["retries"] == 25
    assert rec["evidence"]["total"] == 100
    assert rec["estimated_savings_cents_monthly"] > 0
    assert rec["implementation_difficulty"] == "medium"
    assert "25%" in rec["title"]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_retry_storms_no_data_empty() -> None:
    """No rows (low retry rate filtered by HAVING) -> empty list."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_retry_storms(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 8: _detect_token_waste
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_token_waste_fires() -> None:
    """10:1+ prompt/completion ratio should produce a TOKEN_WASTE recommendation."""
    # model, request_count, avg_input, avg_output, total_cost
    rows = [["gpt-4o", 50, 5000.0, 100.0, 30000]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_token_waste(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.TOKEN_WASTE.value
    assert rec["evidence"]["ratio"] == 50.0
    assert rec["evidence"]["avg_input_tokens"] == 5000
    assert rec["evidence"]["avg_output_tokens"] == 100
    assert rec["estimated_savings_cents_monthly"] > 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_token_waste_no_data_empty() -> None:
    """No rows from ClickHouse -> empty list."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_token_waste(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 9: _detect_off_peak_batch
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_off_peak_batch_fires() -> None:
    """Uniform distribution (low CV) should produce an OFF_PEAK_BATCH recommendation."""
    # 24 hours with nearly identical counts -> CV near 0
    hourly_rows = [[h, 100] for h in range(24)]
    cost_rows = [[500000]]

    call_count = 0

    def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return make_ch_result(hourly_rows)
        return make_ch_result(cost_rows)

    with patch(
        "app.services.recommendation_engine.execute_query",
        side_effect=side_effect,
    ):
        engine = RecommendationEngine()
        result = await engine._detect_off_peak_batch(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.OFF_PEAK_BATCH.value
    assert rec["evidence"]["coefficient_of_variation"] < 0.3
    assert rec["estimated_savings_percentage"] == 50.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_off_peak_batch_high_cv_empty() -> None:
    """Non-uniform distribution (high CV) should return empty list."""
    # Spiky distribution: lots of requests in some hours, zero in others
    hourly_rows = [[h, 1000 if h in (9, 10, 11, 14, 15) else 1] for h in range(24)]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(hourly_rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_off_peak_batch(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_off_peak_batch_too_few_hours_empty() -> None:
    """Fewer than 20 hours of data -> empty list."""
    hourly_rows = [[h, 50] for h in range(10)]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(hourly_rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_off_peak_batch(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 10: _detect_model_version_lag
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_version_lag_fires() -> None:
    """Deprecated model usage should produce a MODEL_VERSION_LAG recommendation."""
    # model, request_count, total_cost
    rows = [["gpt-4-0613", 50, 20000]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_model_version_lag(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.MODEL_VERSION_LAG.value
    assert rec["evidence"]["deprecated_model"] == "gpt-4-0613"
    assert rec["evidence"]["replacement_model"] == "gpt-4o"
    assert rec["estimated_savings_cents_monthly"] > 0
    assert rec["implementation_difficulty"] == "easy"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_version_lag_no_deprecated_empty() -> None:
    """No deprecated models in use -> empty list."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_model_version_lag(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 11: _detect_context_window_waste
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_context_window_waste_fires() -> None:
    """<10% context utilization on expensive model -> CONTEXT_WINDOW_WASTE recommendation."""
    # model, request_count, avg_total_tokens, total_cost
    # gpt-4-32k has 32768 context; 1000 tokens = ~3% utilization
    rows = [["gpt-4-32k-0613", 20, 1000.0, 40000]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_context_window_waste(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.CONTEXT_WINDOW_WASTE.value
    assert rec["evidence"]["context_window"] == 32768
    assert rec["evidence"]["utilization_pct"] < 10.0
    assert rec["estimated_savings_percentage"] == 40.0
    assert rec["implementation_difficulty"] == "easy"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_context_window_waste_high_utilization_empty() -> None:
    """>=10% context utilization -> no recommendation."""
    # gpt-4-32k with 5000 tokens = ~15% utilization
    rows = [["gpt-4-32k-0613", 20, 5000.0, 40000]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_context_window_waste(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 12: _detect_streaming_waste
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_streaming_waste_fires() -> None:
    """Streaming with small outputs -> STREAMING_WASTE recommendation."""
    # model, request_count, avg_output_tokens, avg_latency, total_cost
    rows = [["gpt-4o", 50, 80.0, 200.0, 15000]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_streaming_waste(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.STREAMING_WASTE.value
    assert rec["evidence"]["avg_output_tokens"] == 80
    assert rec["estimated_savings_percentage"] == 8.0
    assert rec["implementation_difficulty"] == "easy"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_streaming_waste_no_data_empty() -> None:
    """No streaming requests with small outputs -> empty."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_streaming_waste(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 13: _detect_cross_provider_savings
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cross_provider_savings_fires() -> None:
    """Cheaper alternative on another provider -> CROSS_PROVIDER_SAVINGS recommendation."""
    # provider, model, request_count, total_cost
    rows = [["anthropic", "claude-3-opus-20240229", 50, 100000]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_cross_provider_savings(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.CROSS_PROVIDER_SAVINGS.value
    assert rec["evidence"]["current_provider"] == "anthropic"
    assert rec["evidence"]["suggested_provider"] == "openai"
    assert rec["evidence"]["savings_pct"] == 60
    assert rec["implementation_difficulty"] == "hard"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cross_provider_savings_no_match_empty() -> None:
    """No matching cross-provider equivalents -> empty."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_cross_provider_savings(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 14: _detect_prompt_template_dedup
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_prompt_template_dedup_fires() -> None:
    """Near-identical prompts (similar token counts) -> PROMPT_TEMPLATE_DEDUP recommendation."""
    # prompt_hash, repetition_count, avg_input_tokens, total_cost
    # Group of 5 prompt hashes with similar token counts (~500)
    rows = [
        [f"hash_{i}", 10, 500.0 + i, 5000]
        for i in range(8)
    ]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_prompt_template_dedup(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.PROMPT_TEMPLATE_DEDUP.value
    assert rec["evidence"]["template_groups"] >= 1
    assert rec["estimated_savings_percentage"] == 20.0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_prompt_template_dedup_too_few_hashes_empty() -> None:
    """Fewer than 5 prompt hashes -> empty (not enough data to detect patterns)."""
    rows = [
        ["hash_1", 5, 500.0, 1000],
        ["hash_2", 5, 501.0, 1000],
    ]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_prompt_template_dedup(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Rule 15: _detect_embedding_dimension_reduction
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_embedding_dimension_reduction_fires() -> None:
    """text-embedding-3-large usage -> EMBEDDING_DIMENSION_REDUCTION recommendation."""
    # model, request_count, total_cost, avg_input_tokens
    rows = [["text-embedding-3-large", 100, 50000, 500.0]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_embedding_dimension_reduction(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.EMBEDDING_DIMENSION_REDUCTION.value
    assert rec["evidence"]["current_model"] == "text-embedding-3-large"
    assert rec["evidence"]["suggested_model"] == "text-embedding-3-small"
    assert rec["estimated_savings_percentage"] == 92.0
    assert rec["implementation_difficulty"] == "easy"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_embedding_dimension_reduction_no_data_empty() -> None:
    """No text-embedding-3-large usage -> empty list."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine._detect_embedding_dimension_reduction(
            WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
        )

    assert result == []


# ---------------------------------------------------------------------------
# Integration: no false positives for clean workspace
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_no_false_positives_clean_workspace() -> None:
    """A well-optimized workspace with no issues should produce zero recommendations from rules 7-15."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()

        results = []
        results.extend(
            await engine._detect_retry_storms(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_token_waste(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_off_peak_batch(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_model_version_lag(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_context_window_waste(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_streaming_waste(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_cross_provider_savings(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_prompt_template_dedup(WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS)
        )
        results.extend(
            await engine._detect_embedding_dimension_reduction(
                WORKSPACE_ID, START_DATE, END_DATE, LOOKBACK_DAYS
            )
        )

    assert results == []
