"""Unit tests for RecommendationEngine.

All external dependencies are mocked:
- app.core.clickhouse.execute_query
- app.core.pricing_config (get_downgrade_paths, get_embedding_downgrades, get_expensive_models)
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.constants import RecommendationType
from app.core.pricing_config import DowngradePath, EmbeddingDowngrade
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

# A reusable downgrade path: gpt-4 → gpt-3.5-turbo, 75% savings, low risk
GPT4_DOWNGRADE = DowngradePath(
    from_model="gpt-4",
    to_model="gpt-3.5-turbo",
    savings_pct=75,
    quality_note="Suitable for simple tasks.",
    risk="low",
)

# A legacy embedding downgrade: text-embedding-ada-002 → text-embedding-3-small
ADA_EMBEDDING_DOWNGRADE = EmbeddingDowngrade(
    from_model="text-embedding-ada-002",
    to_model="text-embedding-3-small",
    savings_pct=80,
    quality_note="Same quality, lower cost.",
)


# ---------------------------------------------------------------------------
# detect_model_downgrade
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_downgrade_fires() -> None:
    """Expensive model with simple tasks should produce a MODEL_DOWNGRADE recommendation."""
    # provider, model, request_count, avg_total_tokens, total_cost_cents
    rows = [["openai", "gpt-4", 20, 250.0, 5000]]
    downgrade_paths = {"openai": [GPT4_DOWNGRADE]}

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result(rows),
        ),
        patch(
            "app.services.recommendation_engine.get_downgrade_paths",
            return_value=downgrade_paths,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_model_downgrade(WORKSPACE_ID, START_DATE, END_DATE)

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.MODEL_DOWNGRADE.value
    assert "gpt-4" in rec["title"]
    assert "gpt-3.5-turbo" in rec["title"]
    assert rec["estimated_savings_cents_monthly"] > 0
    assert rec["estimated_savings_percentage"] == 75.0
    assert rec["evidence"]["current_model"] == "gpt-4"
    assert rec["evidence"]["suggested_model"] == "gpt-3.5-turbo"
    assert rec["evidence"]["request_count"] == 20
    assert rec["implementation_difficulty"] == "easy"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_downgrade_no_data_empty() -> None:
    """No rows from ClickHouse → empty list returned."""
    downgrade_paths = {"openai": [GPT4_DOWNGRADE]}

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result([]),
        ),
        patch(
            "app.services.recommendation_engine.get_downgrade_paths",
            return_value=downgrade_paths,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_model_downgrade(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_downgrade_no_downgrade_path_skips() -> None:
    """Model appears in results but has no matching downgrade path — no recommendation."""
    # gpt-3.5-turbo does not start with 'gpt-4', so GPT4_DOWNGRADE won't match
    rows = [["openai", "gpt-3.5-turbo", 50, 100.0, 10000]]
    downgrade_paths = {"openai": [GPT4_DOWNGRADE]}

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result(rows),
        ),
        patch(
            "app.services.recommendation_engine.get_downgrade_paths",
            return_value=downgrade_paths,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_model_downgrade(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_downgrade_negative_risk_uses_upgrade_title() -> None:
    """A downgrade path with risk='negative' should produce a 'Legacy Model Upgrade' title."""
    negative_path = DowngradePath(
        from_model="gpt-3.5-turbo",
        to_model="gpt-4o-mini",
        savings_pct=20,
        quality_note="Better AND cheaper.",
        risk="negative",
    )
    rows = [["openai", "gpt-3.5-turbo", 15, 200.0, 2000]]
    downgrade_paths = {"openai": [negative_path]}

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result(rows),
        ),
        patch(
            "app.services.recommendation_engine.get_downgrade_paths",
            return_value=downgrade_paths,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_model_downgrade(WORKSPACE_ID, START_DATE, END_DATE)

    assert len(result) == 1
    assert result[0]["title"].startswith("Legacy Model Upgrade")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_model_downgrade_empty_downgrade_paths_returns_empty() -> None:
    """When get_downgrade_paths returns no entries, result is [] without calling execute_query."""
    with (
        patch(
            "app.services.recommendation_engine.get_downgrade_paths",
            return_value={},
        ),
        patch(
            "app.services.recommendation_engine.execute_query",
        ) as mock_exec,
    ):
        engine = RecommendationEngine()
        result = await engine.detect_model_downgrade(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []
    mock_exec.assert_not_called()


# ---------------------------------------------------------------------------
# detect_duplicate_caching
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_duplicate_caching_fires() -> None:
    """Repeated identical prompts above threshold should produce a DUPLICATE_CACHING rec."""
    # prompt_hash, repetition_count, total_cost_cents
    rows = [
        ["hash_abc", 50, 5000],
        ["hash_def", 30, 3000],
    ]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_duplicate_caching(WORKSPACE_ID, START_DATE, END_DATE)

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.DUPLICATE_CACHING.value
    assert rec["estimated_savings_cents_monthly"] > 0
    # total_cacheable = 50 + 30 = 80
    assert rec["evidence"]["total_cacheable_requests"] == 80
    assert rec["evidence"]["unique_repeated_prompts"] == 2
    assert rec["implementation_difficulty"] == "medium"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_duplicate_caching_below_threshold_empty() -> None:
    """No rows returned from ClickHouse (HAVING filters them out) → empty result."""
    # The HAVING repetition_count > 5 is enforced by ClickHouse;
    # simulate by returning 0 rows (e.g., only 2 duplicate calls per hash).
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_duplicate_caching(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_duplicate_caching_savings_calculation() -> None:
    """Savings = 80% of monthly_cost (total_cost * 30/lookback_days * 0.8)."""
    rows = [["hash_xyz", 10, 700]]  # total_cost_cents = 700

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_duplicate_caching(
            WORKSPACE_ID, START_DATE, END_DATE, lookback_days=7
        )

    assert len(result) == 1
    # monthly_cost = int(700 * 30/7) = int(3000) = 3000
    # cache_hit_savings = int(3000 * 0.8) = 2400
    assert result[0]["estimated_savings_cents_monthly"] == 2400


# ---------------------------------------------------------------------------
# detect_cheaper_embeddings
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cheaper_embeddings_fires() -> None:
    """Legacy embedding model in use should produce a CHEAPER_EMBEDDINGS recommendation."""
    # model, request_count, total_cost_cents
    rows = [["text-embedding-ada-002", 500, 4000]]
    embedding_downgrades = {"openai": [ADA_EMBEDDING_DOWNGRADE]}

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result(rows),
        ),
        patch(
            "app.services.recommendation_engine.get_embedding_downgrades",
            return_value=embedding_downgrades,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_cheaper_embeddings(WORKSPACE_ID, START_DATE, END_DATE)

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.CHEAPER_EMBEDDINGS.value
    assert "text-embedding-ada-002" in rec["title"]
    assert "text-embedding-3-small" in rec["title"]
    assert rec["estimated_savings_percentage"] == 80.0
    assert rec["evidence"]["request_count"] == 500
    assert rec["implementation_difficulty"] == "easy"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cheaper_embeddings_no_matching_downgrade() -> None:
    """Model found in ClickHouse but no matching embedding downgrade → no rec."""
    rows = [["text-embedding-unknown-v99", 100, 2000]]
    embedding_downgrades = {"openai": [ADA_EMBEDDING_DOWNGRADE]}  # only ada-002

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result(rows),
        ),
        patch(
            "app.services.recommendation_engine.get_embedding_downgrades",
            return_value=embedding_downgrades,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_cheaper_embeddings(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_cheaper_embeddings_empty_config_returns_empty() -> None:
    """Empty embedding_downgrades config → no query executed, result is []."""
    with (
        patch(
            "app.services.recommendation_engine.get_embedding_downgrades",
            return_value={},
        ),
        patch(
            "app.services.recommendation_engine.execute_query",
        ) as mock_exec,
    ):
        engine = RecommendationEngine()
        result = await engine.detect_cheaper_embeddings(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []
    mock_exec.assert_not_called()


# ---------------------------------------------------------------------------
# detect_prompt_optimization
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_prompt_optimization_fires() -> None:
    """Large inputs with small outputs on expensive models → PROMPT_OPTIMIZATION rec."""
    # prompt_hash, request_count, avg_input_tokens, avg_output_tokens, total_cost_cents
    rows = [
        ["hash_1", 20, 3000.0, 80.0, 10000],
        ["hash_2", 15, 2500.0, 60.0, 7000],
    ]
    expensive_models = ["gpt-4"]

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result(rows),
        ),
        patch(
            "app.services.recommendation_engine.get_expensive_models",
            return_value=expensive_models,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_prompt_optimization(
            WORKSPACE_ID, START_DATE, END_DATE, lookback_days=7
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.PROMPT_OPTIMIZATION.value
    assert rec["evidence"]["unique_prompt_patterns"] == 2
    assert rec["evidence"]["total_requests"] == 35  # 20 + 15
    assert rec["implementation_difficulty"] == "medium"
    # savings = int(monthly_cost * 0.40 * 0.70)
    total_cost = 17000
    monthly_cost = int(total_cost * (30 / 7))
    expected_savings = int(monthly_cost * 0.40 * 0.70)
    assert rec["estimated_savings_cents_monthly"] == expected_savings


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_prompt_optimization_no_rows_empty() -> None:
    """No rows from ClickHouse → empty list."""
    expensive_models = ["gpt-4"]

    with (
        patch(
            "app.services.recommendation_engine.execute_query",
            return_value=make_ch_result([]),
        ),
        patch(
            "app.services.recommendation_engine.get_expensive_models",
            return_value=expensive_models,
        ),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_prompt_optimization(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_prompt_optimization_no_expensive_models_returns_empty() -> None:
    """Empty expensive models list → no query executed, result is []."""
    with (
        patch(
            "app.services.recommendation_engine.get_expensive_models",
            return_value=[],
        ),
        patch(
            "app.services.recommendation_engine.execute_query",
        ) as mock_exec,
    ):
        engine = RecommendationEngine()
        result = await engine.detect_prompt_optimization(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []
    mock_exec.assert_not_called()


# ---------------------------------------------------------------------------
# detect_rate_limit_waste
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_rate_limit_waste_fires() -> None:
    """429 errors at or above threshold → RATE_LIMIT_WASTE recommendation."""
    # provider, count_429
    rows = [["openai", 70], ["anthropic", 15]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_rate_limit_waste(
            WORKSPACE_ID, START_DATE, END_DATE, lookback_days=7
        )

    assert len(result) == 1
    rec = result[0]
    assert rec["type"] == RecommendationType.RATE_LIMIT_WASTE.value
    assert rec["evidence"]["total_429s"] == 85
    assert rec["evidence"]["provider_breakdown"]["openai"] == 70
    assert rec["evidence"]["provider_breakdown"]["anthropic"] == 15
    # avg_per_day = 85 / 7 ≈ 12.1 → medium severity
    assert rec["evidence"]["severity"] == "medium"
    assert rec["estimated_savings_cents_monthly"] == 0  # savings are indirect


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_rate_limit_waste_high_severity() -> None:
    """More than 50 errors/day → severity is 'high'."""
    # 400 errors over 7 days = 57.1/day → high
    rows = [["openai", 400]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_rate_limit_waste(
            WORKSPACE_ID, START_DATE, END_DATE, lookback_days=7
        )

    assert result[0]["evidence"]["severity"] == "high"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_rate_limit_waste_low_severity() -> None:
    """Below 10 errors/day → severity is 'low'."""
    # 14 errors over 7 days = 2/day → low
    rows = [["openai", 14]]

    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result(rows),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_rate_limit_waste(
            WORKSPACE_ID, START_DATE, END_DATE, lookback_days=7
        )

    assert result[0]["evidence"]["severity"] == "low"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_detect_rate_limit_waste_no_rows_empty() -> None:
    """No rows from ClickHouse → empty list (below minimum threshold)."""
    with patch(
        "app.services.recommendation_engine.execute_query",
        return_value=make_ch_result([]),
    ):
        engine = RecommendationEngine()
        result = await engine.detect_rate_limit_waste(WORKSPACE_ID, START_DATE, END_DATE)

    assert result == []


# ---------------------------------------------------------------------------
# generate_recommendations (aggregation)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_generate_recommendations_aggregates_all_types() -> None:
    """generate_recommendations should collect results from all detect methods."""

    def dummy_rec(rtype: str) -> list[dict]:
        return [{"type": rtype, "title": "t", "description": "d"}]

    engine = RecommendationEngine()

    # Patch all 5 original detect methods
    original_patches = {
        "detect_model_downgrade": AsyncMock(return_value=dummy_rec(RecommendationType.MODEL_DOWNGRADE.value)),
        "detect_duplicate_caching": AsyncMock(return_value=dummy_rec(RecommendationType.DUPLICATE_CACHING.value)),
        "detect_cheaper_embeddings": AsyncMock(return_value=dummy_rec(RecommendationType.CHEAPER_EMBEDDINGS.value)),
        "detect_prompt_optimization": AsyncMock(return_value=dummy_rec(RecommendationType.PROMPT_OPTIMIZATION.value)),
        "detect_rate_limit_waste": AsyncMock(return_value=dummy_rec(RecommendationType.RATE_LIMIT_WASTE.value)),
    }

    # Patch all WS3 + Phase 2 ICP + Gemini detect methods (return empty so they don't hit ClickHouse)
    ws3_methods = [
        "_detect_retry_storms",
        "_detect_token_waste",
        "_detect_off_peak_batch",
        "_detect_model_version_lag",
        "_detect_context_window_waste",
        "_detect_streaming_waste",
        "_detect_cross_provider_savings",
        "_detect_prompt_template_dedup",
        "_detect_embedding_dimension_reduction",
        "_detect_context_stuffing",
        "_detect_tts_model_downgrade",
        "_detect_tts_duplicate",
        "_detect_agent_run_anomaly",
        "_detect_gemini_flash_lite_downgrade",
        "_detect_gemini_batch_api_opportunity",
        "_detect_gemini_thinking_token_waste",
        "_detect_gemini_context_caching_signal",
        "_detect_gemini_long_context_cost",
    ]

    for method_name in ws3_methods:
        setattr(engine, method_name, AsyncMock(return_value=[]))
    for method_name, mock in original_patches.items():
        setattr(engine, method_name, mock)

    result = await engine.generate_recommendations(workspace_id=WORKSPACE_ID)

    assert len(result) == 5
    types_found = {r["type"] for r in result}
    assert types_found == {
        RecommendationType.MODEL_DOWNGRADE.value,
        RecommendationType.DUPLICATE_CACHING.value,
        RecommendationType.CHEAPER_EMBEDDINGS.value,
        RecommendationType.PROMPT_OPTIMIZATION.value,
        RecommendationType.RATE_LIMIT_WASTE.value,
    }


@pytest.mark.unit
@pytest.mark.asyncio
async def test_generate_recommendations_empty_when_all_detect_empty() -> None:
    """All detect methods returning [] → empty recommendations list."""
    engine = RecommendationEngine()

    # Patch all detect methods to return empty
    all_methods = [
        "detect_model_downgrade",
        "detect_duplicate_caching",
        "detect_cheaper_embeddings",
        "detect_prompt_optimization",
        "detect_rate_limit_waste",
        "_detect_retry_storms",
        "_detect_token_waste",
        "_detect_off_peak_batch",
        "_detect_model_version_lag",
        "_detect_context_window_waste",
        "_detect_gemini_flash_lite_downgrade",
        "_detect_gemini_batch_api_opportunity",
        "_detect_gemini_thinking_token_waste",
        "_detect_gemini_context_caching_signal",
        "_detect_gemini_long_context_cost",
        "_detect_streaming_waste",
        "_detect_cross_provider_savings",
        "_detect_prompt_template_dedup",
        "_detect_embedding_dimension_reduction",
        "_detect_context_stuffing",
        "_detect_tts_model_downgrade",
        "_detect_tts_duplicate",
        "_detect_agent_run_anomaly",
    ]
    for method_name in all_methods:
        setattr(engine, method_name, AsyncMock(return_value=[]))

    result = await engine.generate_recommendations(workspace_id=WORKSPACE_ID)

    assert result == []


# ---------------------------------------------------------------------------
# _find_downgrade (internal helper)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_find_downgrade_longest_prefix_match() -> None:
    """_find_downgrade should pick the longest matching prefix when multiple match."""
    short_path = DowngradePath("gpt-4", "gpt-3.5-turbo", 75, "note1")
    long_path = DowngradePath("gpt-4-turbo", "gpt-4o-mini", 40, "note2")
    downgrade_paths = {"openai": [short_path, long_path]}

    engine = RecommendationEngine()
    result = engine._find_downgrade("gpt-4-turbo-preview", "openai", downgrade_paths)

    # "gpt-4-turbo" is a longer prefix than "gpt-4"
    assert result == long_path


@pytest.mark.unit
def test_find_downgrade_no_match_returns_none() -> None:
    """_find_downgrade returns None when no prefix matches the model."""
    downgrade_paths = {"openai": [GPT4_DOWNGRADE]}

    engine = RecommendationEngine()
    result = engine._find_downgrade("claude-3-opus", "anthropic", downgrade_paths)

    assert result is None


@pytest.mark.unit
def test_find_downgrade_wrong_provider_returns_none() -> None:
    """_find_downgrade returns None when provider has no entries."""
    downgrade_paths = {"openai": [GPT4_DOWNGRADE]}

    engine = RecommendationEngine()
    result = engine._find_downgrade("gpt-4", "anthropic", downgrade_paths)

    assert result is None


# ---------------------------------------------------------------------------
# _find_embedding_downgrade (internal helper)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_find_embedding_downgrade_longest_prefix_match() -> None:
    """_find_embedding_downgrade picks the longest matching prefix."""
    short_ed = EmbeddingDowngrade("text-embedding", "text-embedding-3-small", 70, "note")
    long_ed = ADA_EMBEDDING_DOWNGRADE  # from_model="text-embedding-ada-002"
    embedding_downgrades = {"openai": [short_ed, long_ed]}

    engine = RecommendationEngine()
    result = engine._find_embedding_downgrade("text-embedding-ada-002-v3", embedding_downgrades)

    # "text-embedding-ada-002" is longer than "text-embedding"
    assert result == long_ed


@pytest.mark.unit
def test_find_embedding_downgrade_no_match_returns_none() -> None:
    """_find_embedding_downgrade returns None when no prefix matches."""
    embedding_downgrades = {"openai": [ADA_EMBEDDING_DOWNGRADE]}

    engine = RecommendationEngine()
    result = engine._find_embedding_downgrade("voyage-large-2", embedding_downgrades)

    assert result is None


# ---------------------------------------------------------------------------
# Backward compatibility: keep original placeholder test
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_implementation_guides_exist() -> None:
    """Test that implementation guides are generated for all recommendation types."""
    from app.services.recommendation_service import RecommendationService

    service = RecommendationService(None)  # No DB needed for this test

    for rec_type in RecommendationType:
        guide = service._generate_implementation_guide(rec_type.value)
        assert guide is not None
        assert len(guide) > 100  # Should be substantial
        assert "```" in guide  # Should contain code examples
