"""
Unit tests for app/services/provider_pricing.py.

Covers:
- Model equivalence lookups
- Pricing data completeness
- Unknown model handling
- Pricing values are positive
"""

import pytest

from app.services.provider_pricing import (
    MODEL_EQUIVALENCES,
    PROVIDER_PRICING,
    get_all_providers,
    get_equivalent_models,
    get_model_pricing,
)


# ---------------------------------------------------------------------------
# test_get_equivalent_models_gpt4o
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_get_equivalent_models_gpt4o():
    """gpt-4o has equivalents from anthropic, google, and cohere."""
    equivalents = get_equivalent_models("gpt-4o")

    assert len(equivalents) >= 3
    providers = {eq["provider"] for eq in equivalents}
    assert "anthropic" in providers
    assert "google" in providers
    assert "cohere" in providers

    # Each equivalent should have pricing info
    for eq in equivalents:
        assert "pricing" in eq
        assert "input" in eq["pricing"]
        assert "output" in eq["pricing"]


# ---------------------------------------------------------------------------
# test_pricing_data_completeness
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_pricing_data_completeness():
    """Every model in PROVIDER_PRICING has both input and output prices."""
    for provider, models in PROVIDER_PRICING.items():
        for model_name, pricing in models.items():
            assert "input" in pricing, f"{provider}/{model_name} missing 'input' price"
            assert "output" in pricing, f"{provider}/{model_name} missing 'output' price"


# ---------------------------------------------------------------------------
# test_unknown_model_returns_empty
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_unknown_model_returns_empty():
    """Unknown model returns empty equivalence list."""
    equivalents = get_equivalent_models("nonexistent-model-xyz")
    assert equivalents == []


# ---------------------------------------------------------------------------
# test_pricing_values_positive
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_pricing_values_positive():
    """All pricing values are non-negative."""
    for provider, models in PROVIDER_PRICING.items():
        for model_name, pricing in models.items():
            assert pricing["input"] >= 0, f"{provider}/{model_name} has negative input price"
            assert pricing["output"] >= 0, f"{provider}/{model_name} has negative output price"


# ---------------------------------------------------------------------------
# test_get_model_pricing
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_get_model_pricing():
    """get_model_pricing returns correct data for known models."""
    pricing = get_model_pricing("openai", "gpt-4o")
    assert pricing is not None
    assert pricing["input"] == 2.50
    assert pricing["output"] == 10.00

    # Unknown model returns None
    assert get_model_pricing("openai", "nonexistent") is None
    assert get_model_pricing("nonexistent-provider", "gpt-4o") is None


# ---------------------------------------------------------------------------
# test_get_all_providers
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_get_all_providers():
    """get_all_providers returns all provider names."""
    providers = get_all_providers()
    assert "openai" in providers
    assert "anthropic" in providers
    assert "google" in providers
    assert "cohere" in providers
    assert "togetherai" in providers


# ---------------------------------------------------------------------------
# test_equivalence_symmetry
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_equivalence_models_exist_in_pricing():
    """All models referenced in MODEL_EQUIVALENCES exist in PROVIDER_PRICING."""
    all_models = set()
    for provider, models in PROVIDER_PRICING.items():
        for model_name in models:
            all_models.add(model_name)

    for source_model, equivalents in MODEL_EQUIVALENCES.items():
        assert source_model in all_models, f"Source model {source_model} not in pricing"
        for eq_model in equivalents:
            assert eq_model in all_models, f"Equivalent model {eq_model} not in pricing"
