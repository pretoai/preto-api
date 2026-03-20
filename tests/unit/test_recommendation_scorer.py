"""Unit tests for RecommendationScorer (ML confidence scoring)."""

import pytest

from app.services.ml.recommendation_scorer import RecommendationScorer


def _make_training_data(n: int = 50) -> list[dict]:
    """Generate synthetic training data with a clear pattern:
    - High savings + easy difficulty -> accepted
    - Low savings + hard difficulty -> dismissed
    """
    data = []
    for i in range(n):
        is_high_value = i % 2 == 0
        data.append({
            "estimated_savings_cents_monthly": 5000 if is_high_value else 100,
            "estimated_savings_percentage": 40.0 if is_high_value else 2.0,
            "type": "model_downgrade" if is_high_value else "streaming_waste",
            "implementation_difficulty": "easy" if is_high_value else "hard",
            "accepted": is_high_value,
        })
    return data


def _make_recommendations() -> list[dict]:
    """Create test recommendations for scoring."""
    return [
        {
            "type": "model_downgrade",
            "estimated_savings_cents_monthly": 10000,
            "estimated_savings_percentage": 50.0,
            "implementation_difficulty": "easy",
        },
        {
            "type": "streaming_waste",
            "estimated_savings_cents_monthly": 200,
            "estimated_savings_percentage": 5.0,
            "implementation_difficulty": "hard",
        },
        {
            "type": "model_downgrade",
            "estimated_savings_cents_monthly": 5000,
            "estimated_savings_percentage": 30.0,
            "implementation_difficulty": "medium",
        },
    ]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_scorer_handles_cold_start() -> None:
    """Untrained scorer should return default 0.5 confidence for all items."""
    scorer = RecommendationScorer()
    recs = _make_recommendations()

    scores = scorer.predict(recs)

    assert len(scores) == 3
    assert all(s == 0.5 for s in scores)


@pytest.mark.unit
def test_scorer_trains_on_historical_data() -> None:
    """Scorer should train successfully on sufficient historical data."""
    scorer = RecommendationScorer()
    data = _make_training_data(50)

    result = scorer.train(data)

    assert result["status"] == "trained"
    assert result["samples"] == 50
    assert result["accuracy"] > 0.7  # Should learn the clear pattern
    assert scorer.is_trained is True


@pytest.mark.unit
def test_scorer_insufficient_data() -> None:
    """Scorer should return insufficient_data when fewer than 10 samples."""
    scorer = RecommendationScorer()

    result = scorer.train([{"accepted": True}] * 5)

    assert result["status"] == "insufficient_data"
    assert result["samples"] == 5
    assert scorer.is_trained is False


@pytest.mark.unit
def test_scorer_insufficient_data_empty() -> None:
    """Scorer should handle empty data gracefully."""
    scorer = RecommendationScorer()

    result = scorer.train([])

    assert result["status"] == "insufficient_data"
    assert result["samples"] == 0


@pytest.mark.unit
def test_scorer_insufficient_data_none() -> None:
    """Scorer should handle None data gracefully."""
    scorer = RecommendationScorer()

    result = scorer.train(None)

    assert result["status"] == "insufficient_data"


@pytest.mark.unit
def test_scorer_ranks_high_savings_first() -> None:
    """After training, high-savings easy recommendations should rank first."""
    scorer = RecommendationScorer()
    data = _make_training_data(100)
    scorer.train(data)

    recs = _make_recommendations()
    ranked = scorer.score_and_rank(recs)

    assert len(ranked) == 3
    # All should have confidence_score set
    assert all("confidence_score" in r for r in ranked)
    # The first item should be the highest utility (confidence * savings)
    # The $100 model_downgrade with easy difficulty should score highest
    assert ranked[0]["estimated_savings_cents_monthly"] >= ranked[-1]["estimated_savings_cents_monthly"]
    # Utility = confidence * savings; first should have highest utility
    first_utility = ranked[0]["confidence_score"] * ranked[0]["estimated_savings_cents_monthly"]
    last_utility = ranked[-1]["confidence_score"] * ranked[-1]["estimated_savings_cents_monthly"]
    assert first_utility >= last_utility


@pytest.mark.unit
def test_scorer_score_and_rank_empty() -> None:
    """score_and_rank should handle empty list."""
    scorer = RecommendationScorer()

    result = scorer.score_and_rank([])

    assert result == []


@pytest.mark.unit
def test_scorer_predict_after_training() -> None:
    """After training, predictions should be between 0 and 1."""
    scorer = RecommendationScorer()
    data = _make_training_data(50)
    scorer.train(data)

    recs = _make_recommendations()
    scores = scorer.predict(recs)

    assert len(scores) == 3
    assert all(0.0 <= s <= 1.0 for s in scores)


@pytest.mark.unit
def test_scorer_cold_start_ranking() -> None:
    """Untrained scorer should rank by savings (all confidence = 0.5)."""
    scorer = RecommendationScorer()
    recs = _make_recommendations()

    ranked = scorer.score_and_rank(recs)

    # All confidence scores should be 0.5
    assert all(r["confidence_score"] == 0.5 for r in ranked)
    # Should be sorted by savings descending (since confidence is equal)
    savings = [r["estimated_savings_cents_monthly"] for r in ranked]
    assert savings == sorted(savings, reverse=True)
