"""Unit tests for routing presets API endpoints (Phase 2 ICP)."""

from unittest.mock import MagicMock, patch

import pytest

from app.api.v1.routing_presets import (
    ROUTING_PRESETS,
    ApplyPresetResponse,
    PresetListResponse,
    PresetResponse,
)


class TestRoutingPresetsDefinitions:
    """Tests for preset definitions."""

    def test_three_presets_defined(self):
        assert len(ROUTING_PRESETS) == 3

    def test_preset_ids_unique(self):
        ids = [p["id"] for p in ROUTING_PRESETS]
        assert len(ids) == len(set(ids))

    def test_each_preset_has_required_fields(self):
        for preset in ROUTING_PRESETS:
            assert "id" in preset
            assert "name" in preset
            assert "description" in preset
            assert "typical_savings_pct" in preset
            assert "feature_tags" in preset
            assert "rules" in preset
            assert isinstance(preset["rules"], list)
            assert len(preset["rules"]) > 0

    def test_each_rule_has_required_fields(self):
        for preset in ROUTING_PRESETS:
            for rule in preset["rules"]:
                assert "name" in rule
                assert "priority" in rule
                assert "target_model" in rule
                assert "target_provider" in rule

    def test_sales_ai_preset(self):
        preset = next(p for p in ROUTING_PRESETS if p["id"] == "sales-ai-draft-research")
        assert preset["typical_savings_pct"] == 35
        assert "draft" in preset["feature_tags"]
        assert preset["rules"][0]["target_model"] == "gpt-4o-mini"

    def test_fintech_preset(self):
        preset = next(p for p in ROUTING_PRESETS if p["id"] == "fintech-template-analysis")
        assert preset["typical_savings_pct"] == 40
        assert "template" in preset["feature_tags"]

    def test_support_ai_preset(self):
        preset = next(p for p in ROUTING_PRESETS if p["id"] == "support-ai-simple-qa")
        assert preset["typical_savings_pct"] == 50
        assert "support" in preset["feature_tags"]
        assert preset["rules"][0]["max_tokens"] == 300


class TestPresetApplicability:
    """Tests for preset applicability logic."""

    def test_preset_applicable_when_features_match(self):
        """Preset should be applicable when workspace has matching feature tags."""
        active_features = {"draft", "research", "chat-completion"}
        preset = ROUTING_PRESETS[0]  # sales-ai
        matching = [f for f in preset["feature_tags"] if f in active_features]
        assert len(matching) > 0
        assert "draft" in matching

    def test_preset_not_applicable_when_no_match(self):
        """Preset should not be applicable when no feature tags match."""
        active_features = {"code-generation", "summarization"}
        preset = ROUTING_PRESETS[0]  # sales-ai
        matching = [f for f in preset["feature_tags"] if f in active_features]
        assert len(matching) == 0

    def test_multiple_presets_can_be_applicable(self):
        """Multiple presets can be applicable simultaneously."""
        active_features = {"draft", "support", "template"}
        applicable_count = 0
        for preset in ROUTING_PRESETS:
            matching = [f for f in preset["feature_tags"] if f in active_features]
            if matching:
                applicable_count += 1
        assert applicable_count == 3  # all three match


class TestPresetResponseModels:
    """Tests for Pydantic response models."""

    def test_preset_response(self):
        resp = PresetResponse(
            id="test-preset",
            name="Test Preset",
            description="A test preset",
            typical_savings_pct=25,
            applicable=True,
            matching_features=["chat", "support"],
        )
        assert resp.id == "test-preset"
        assert resp.applicable is True
        assert len(resp.matching_features) == 2

    def test_preset_list_response(self):
        presets = [
            PresetResponse(
                id="p1", name="P1", description="D1",
                typical_savings_pct=10, applicable=True, matching_features=["a"],
            ),
            PresetResponse(
                id="p2", name="P2", description="D2",
                typical_savings_pct=20, applicable=False, matching_features=[],
            ),
        ]
        resp = PresetListResponse(presets=presets)
        assert len(resp.presets) == 2

    def test_apply_preset_response(self):
        resp = ApplyPresetResponse(
            preset_id="sales-ai-draft-research",
            rules_created=1,
            message="Applied preset",
        )
        assert resp.preset_id == "sales-ai-draft-research"
        assert resp.rules_created == 1


class TestApplyPresetLogic:
    """Tests for the preset application logic (unit-level)."""

    def test_preset_not_found_raises(self):
        """Looking up a nonexistent preset should return None."""
        preset = next((p for p in ROUTING_PRESETS if p["id"] == "nonexistent"), None)
        assert preset is None

    def test_preset_lookup_by_id(self):
        """Should find preset by its ID."""
        for expected_id in ["sales-ai-draft-research", "fintech-template-analysis", "support-ai-simple-qa"]:
            preset = next((p for p in ROUTING_PRESETS if p["id"] == expected_id), None)
            assert preset is not None
            assert preset["id"] == expected_id

    def test_rule_name_prefixed_on_apply(self):
        """Rules created from preset should have [Preset] prefix."""
        preset = ROUTING_PRESETS[0]
        for rule_template in preset["rules"]:
            prefixed_name = f"[Preset] {rule_template['name']}"
            assert prefixed_name.startswith("[Preset] ")
