"""Unit tests for enhanced API key features (WS9)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.keys import PretoKeyCreate, PretoKeyResponse, PretoKeyUpdate


class TestPretoKeyCreateSchema:
    """Tests for the enhanced PretoKeyCreate schema."""

    def test_create_key_with_budget(self):
        """WS9: Creating a key with a monthly budget."""
        data = PretoKeyCreate(
            name="Budget Key",
            monthly_budget_usd=50.0,
        )
        assert data.name == "Budget Key"
        assert data.monthly_budget_usd == 50.0
        assert data.tpm_limit is None
        assert data.rpm_limit is None
        assert data.allowed_models is None

    def test_create_key_with_tpm_limit(self):
        """WS9: Creating a key with a TPM limit."""
        data = PretoKeyCreate(
            name="TPM Limited Key",
            tpm_limit=100000,
        )
        assert data.name == "TPM Limited Key"
        assert data.tpm_limit == 100000
        assert data.monthly_budget_usd is None

    def test_create_key_with_rpm_limit(self):
        """WS9: Creating a key with an RPM limit."""
        data = PretoKeyCreate(
            name="RPM Limited Key",
            rpm_limit=60,
        )
        assert data.name == "RPM Limited Key"
        assert data.rpm_limit == 60

    def test_create_key_with_allowed_models(self):
        """WS9: Creating a key with allowed model restrictions."""
        data = PretoKeyCreate(
            name="Model Restricted Key",
            allowed_models=["gpt-4o", "gpt-4o-mini", "claude-3-5-sonnet-20241022"],
        )
        assert data.name == "Model Restricted Key"
        assert data.allowed_models == ["gpt-4o", "gpt-4o-mini", "claude-3-5-sonnet-20241022"]

    def test_create_key_with_all_enhanced_fields(self):
        """WS9: Creating a key with all enhanced fields."""
        data = PretoKeyCreate(
            name="Full Enhanced Key",
            description="A fully configured virtual key",
            monthly_budget_usd=100.0,
            tpm_limit=200000,
            rpm_limit=120,
            allowed_models=["gpt-4o"],
        )
        assert data.name == "Full Enhanced Key"
        assert data.description == "A fully configured virtual key"
        assert data.monthly_budget_usd == 100.0
        assert data.tpm_limit == 200000
        assert data.rpm_limit == 120
        assert data.allowed_models == ["gpt-4o"]

    def test_create_key_backward_compatible(self):
        """WS9: Existing key creation without enhanced fields still works."""
        data = PretoKeyCreate(name="Simple Key")
        assert data.name == "Simple Key"
        assert data.monthly_budget_usd is None
        assert data.tpm_limit is None
        assert data.rpm_limit is None
        assert data.allowed_models is None

    def test_create_key_negative_budget_rejected(self):
        """WS9: Negative budget should be rejected by validation."""
        with pytest.raises(Exception):
            PretoKeyCreate(name="Bad Key", monthly_budget_usd=-10.0)

    def test_create_key_negative_tpm_rejected(self):
        """WS9: Negative TPM limit should be rejected by validation."""
        with pytest.raises(Exception):
            PretoKeyCreate(name="Bad Key", tpm_limit=-1)

    def test_create_key_negative_rpm_rejected(self):
        """WS9: Negative RPM limit should be rejected by validation."""
        with pytest.raises(Exception):
            PretoKeyCreate(name="Bad Key", rpm_limit=-1)


class TestPretoKeyUpdateSchema:
    """Tests for the PretoKeyUpdate schema."""

    def test_update_budget_only(self):
        """WS9: Update only the budget field."""
        data = PretoKeyUpdate(monthly_budget_usd=75.0)
        assert data.monthly_budget_usd == 75.0
        assert data.name is None
        assert data.tpm_limit is None

    def test_update_all_fields(self):
        """WS9: Update all fields at once."""
        data = PretoKeyUpdate(
            name="Updated Key",
            monthly_budget_usd=200.0,
            tpm_limit=500000,
            rpm_limit=300,
            allowed_models=["gpt-4o", "claude-3-5-sonnet-20241022"],
        )
        assert data.name == "Updated Key"
        assert data.monthly_budget_usd == 200.0
        assert data.tpm_limit == 500000
        assert data.rpm_limit == 300
        assert len(data.allowed_models) == 2


class TestPretoKeyResponseSchema:
    """Tests for the enhanced PretoKeyResponse schema."""

    def test_response_includes_enhanced_fields(self):
        """WS9: Response schema includes budget/TPM/RPM/models."""
        data = PretoKeyResponse(
            id=1,
            name="Test Key",
            description=None,
            key_prefix="pk_",
            hint="abcd",
            is_active=True,
            created_at="2026-03-21T00:00:00",
            last_used_at=None,
            monthly_budget_usd=50.0,
            tpm_limit=100000,
            rpm_limit=60,
            allowed_models=["gpt-4o"],
        )
        assert data.monthly_budget_usd == 50.0
        assert data.tpm_limit == 100000
        assert data.rpm_limit == 60
        assert data.allowed_models == ["gpt-4o"]

    def test_response_defaults_none_for_enhanced_fields(self):
        """WS9: Enhanced fields default to None for backward compatibility."""
        data = PretoKeyResponse(
            id=1,
            name="Old Key",
            description=None,
            key_prefix="pk_",
            hint="wxyz",
            is_active=True,
            created_at="2026-03-21T00:00:00",
            last_used_at=None,
        )
        assert data.monthly_budget_usd is None
        assert data.tpm_limit is None
        assert data.rpm_limit is None
        assert data.allowed_models is None
