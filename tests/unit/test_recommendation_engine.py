"""Unit tests for recommendation engine."""

import pytest

from app.core.constants import RecommendationType
from app.services.recommendation_engine import RecommendationEngine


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
