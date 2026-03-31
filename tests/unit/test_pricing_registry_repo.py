"""
Unit tests for app/repositories/pricing_registry_repo.py.

All tests use AsyncMock to avoid PostgreSQL-specific DDL (JSONB) that is not
supported by SQLite. The repo logic (counting, fallback chain, override merge)
is verified by controlling what the mocked DB returns.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pricing import ModelPricingRegistry, PricingOverride
from app.repositories.pricing_registry_repo import PricingRegistryRepo


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _registry_entry(**kwargs: object) -> dict:
    defaults = {
        "litellm_key": "openai/gpt-4o",
        "provider": "openai",
        "model_name": "gpt-4o",
        "input_price_per_m": 2.5,
        "output_price_per_m": 10.0,
        "char_price_per_m": None,
        "context_window": 128000,
        "max_output_tokens": 4096,
        "supports_function_calling": True,
        "supports_vision": True,
        "supports_streaming": True,
        "supports_response_schema": False,
        "supports_reasoning": False,
        "supports_prompt_caching": False,
        "source_url": None,
        "litellm_raw": {},
    }
    defaults.update(kwargs)
    return defaults


# ---------------------------------------------------------------------------
# get_etag
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_etag_empty_registry_returns_sentinel():
    repo = PricingRegistryRepo()
    db = AsyncMock()
    # Both scalar calls return None (empty tables)
    db.scalar = AsyncMock(return_value=None)

    etag = await repo.get_etag(db)
    assert etag == "empty"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_etag_non_empty_returns_16char_hex():
    repo = PricingRegistryRepo()
    db = AsyncMock()
    # Simulate a non-None updated_at from the registry table
    db.scalar = AsyncMock(side_effect=[datetime(2025, 1, 1, tzinfo=UTC), None])

    etag = await repo.get_etag(db)
    assert etag != "empty"
    assert len(etag) == 16  # sha256 hex[:16]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_etag_changes_when_updated_at_changes():
    repo = PricingRegistryRepo()
    db1 = AsyncMock()
    db1.scalar = AsyncMock(side_effect=[datetime(2025, 1, 1, tzinfo=UTC), None])
    db2 = AsyncMock()
    db2.scalar = AsyncMock(side_effect=[datetime(2025, 6, 1, tzinfo=UTC), None])

    etag1 = await repo.get_etag(db1)
    etag2 = await repo.get_etag(db2)
    assert etag1 != etag2


# ---------------------------------------------------------------------------
# upsert_from_litellm — SQLite compatibility note
# ---------------------------------------------------------------------------
# SQLite does not support pg_insert ON CONFLICT syntax.
# We test add/update/unchanged counting logic via mocking the DB execution
# so the unit tests remain fast and portable.


@pytest.mark.unit
@pytest.mark.asyncio
async def test_upsert_adds_new_models():
    """First upsert of two new models: added=2, updated=0, unchanged=0."""
    repo = PricingRegistryRepo()
    db = AsyncMock()

    # Simulate no existing rows
    existing_result = MagicMock()
    existing_result.all.return_value = []
    db.execute = AsyncMock(return_value=existing_result)
    db.commit = AsyncMock()

    entries = [
        _registry_entry(litellm_key="openai/gpt-4o", model_name="gpt-4o"),
        _registry_entry(litellm_key="anthropic/claude-sonnet-4-5", model_name="claude-sonnet-4-5", provider="anthropic"),
    ]

    added, updated, unchanged = await repo.upsert_from_litellm(db, entries)
    assert added == 2
    assert updated == 0
    assert unchanged == 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_upsert_updates_changed_prices():
    """When a price changes, the entry counts as updated."""
    repo = PricingRegistryRepo()
    db = AsyncMock()

    # Simulate one existing row with old pricing
    old_row = MagicMock()
    old_row.litellm_key = "openai/gpt-4o"
    old_row._asdict.return_value = {
        "litellm_key": "openai/gpt-4o",
        "input_price_per_m": 5.0,      # old price
        "output_price_per_m": 20.0,
        "char_price_per_m": None,
        "context_window": 128000,
        "max_output_tokens": 4096,
        "supports_function_calling": True,
        "supports_vision": True,
        "supports_streaming": True,
        "supports_response_schema": False,
        "supports_reasoning": False,
        "supports_prompt_caching": False,
    }
    existing_result = MagicMock()
    existing_result.all.return_value = [old_row]
    db.execute = AsyncMock(return_value=existing_result)
    db.commit = AsyncMock()

    entries = [_registry_entry(input_price_per_m=2.5)]  # price changed

    added, updated, unchanged = await repo.upsert_from_litellm(db, entries)
    assert updated == 1
    assert added == 0
    assert unchanged == 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_upsert_skips_unchanged_rows():
    """Unchanged rows are counted but not written to DB."""
    repo = PricingRegistryRepo()
    db = AsyncMock()

    entry = _registry_entry()
    # Simulate existing row with identical data
    old_row = MagicMock()
    old_row.litellm_key = entry["litellm_key"]
    old_row._asdict.return_value = {
        "litellm_key": entry["litellm_key"],
        "input_price_per_m": entry["input_price_per_m"],
        "output_price_per_m": entry["output_price_per_m"],
        "char_price_per_m": entry["char_price_per_m"],
        "context_window": entry["context_window"],
        "max_output_tokens": entry["max_output_tokens"],
        "supports_function_calling": entry["supports_function_calling"],
        "supports_vision": entry["supports_vision"],
        "supports_streaming": entry["supports_streaming"],
        "supports_response_schema": entry["supports_response_schema"],
        "supports_reasoning": entry["supports_reasoning"],
        "supports_prompt_caching": entry["supports_prompt_caching"],
    }
    existing_result = MagicMock()
    existing_result.all.return_value = [old_row]
    execute_calls = []

    async def track_execute(stmt):
        execute_calls.append(stmt)
        return existing_result

    db.execute = track_execute
    db.commit = AsyncMock()

    added, updated, unchanged = await repo.upsert_from_litellm(db, [entry])
    assert unchanged == 1
    assert added == 0
    assert updated == 0
    # Only the SELECT should have been called (no INSERT/UPDATE for unchanged)
    assert len(execute_calls) == 1


@pytest.mark.unit
@pytest.mark.asyncio
async def test_upsert_empty_list_returns_zeros():
    repo = PricingRegistryRepo()
    db = AsyncMock()

    added, updated, unchanged = await repo.upsert_from_litellm(db, [])
    assert (added, updated, unchanged) == (0, 0, 0)
    db.execute.assert_not_called()


# ---------------------------------------------------------------------------
# get_all_effective — override merge (mocked DB)
# ---------------------------------------------------------------------------


def _mock_registry_row(
    provider: str = "openai",
    model_name: str = "gpt-4o",
    input_price: float = 5.0,
    output_price: float = 20.0,
) -> MagicMock:
    row = MagicMock(spec=ModelPricingRegistry)
    row.provider = provider
    row.model_name = model_name
    row.input_price_per_m = input_price
    row.output_price_per_m = output_price
    row.char_price_per_m = None
    row.context_window = 128000
    row.max_output_tokens = 4096
    row.supports_function_calling = True
    row.supports_vision = False
    row.supports_streaming = True
    row.supports_response_schema = False
    row.supports_reasoning = False
    row.supports_prompt_caching = False
    row.updated_at = datetime(2025, 1, 1, tzinfo=UTC)
    return row


def _mock_override_row(
    provider: str = "openai",
    model_name: str = "gpt-4o",
    input_price: float | None = None,
    output_price: float | None = None,
    is_active: bool = True,
) -> MagicMock:
    ov = MagicMock(spec=PricingOverride)
    ov.provider = provider
    ov.model_name = model_name
    ov.input_price_per_m = input_price
    ov.output_price_per_m = output_price
    ov.char_price_per_m = None
    ov.context_window = None
    ov.max_output_tokens = None
    ov.is_active = is_active
    ov.updated_at = datetime(2025, 2, 1, tzinfo=UTC)
    return ov


def _make_execute_mock(registry_rows: list, override_rows: list) -> AsyncMock:
    """Build a db.execute mock that returns registry rows on first call, overrides on second."""
    call_count = 0

    async def _execute(stmt):
        nonlocal call_count
        call_count += 1
        result = MagicMock()
        if call_count == 1:
            result.scalars.return_value.all.return_value = registry_rows
        else:
            result.scalars.return_value.all.return_value = override_rows
        return result

    return _execute


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_all_effective_override_wins_partial():
    """Override sets only input_price_per_m; output stays from registry."""
    repo = PricingRegistryRepo()
    db = AsyncMock()

    reg_row = _mock_registry_row(input_price=5.0, output_price=20.0)
    ov_row = _mock_override_row(input_price=1.0, output_price=None)  # only override input

    db.execute = _make_execute_mock([reg_row], [ov_row])

    entries = await repo.get_all_effective(db)

    assert len(entries) == 1
    assert entries[0]["input_price_per_m"] == 1.0    # overridden
    assert entries[0]["output_price_per_m"] == 20.0  # from registry
    assert entries[0]["overridden"] is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_all_effective_inactive_override_ignored():
    """An inactive override should NOT be applied (repo filters is_active=True)."""
    repo = PricingRegistryRepo()
    db = AsyncMock()

    reg_row = _mock_registry_row(input_price=5.0, output_price=20.0)
    # Repo query uses WHERE is_active=True; we simulate empty override result
    db.execute = _make_execute_mock([reg_row], [])  # no active overrides returned

    entries = await repo.get_all_effective(db)

    assert entries[0]["input_price_per_m"] == 5.0  # registry value
    assert entries[0]["overridden"] is False


@pytest.mark.unit
@pytest.mark.asyncio
async def test_get_all_effective_no_matching_override():
    """When override is for a different model, registry value wins."""
    repo = PricingRegistryRepo()
    db = AsyncMock()

    reg_row = _mock_registry_row(provider="openai", model_name="gpt-4o", input_price=5.0)
    ov_row = _mock_override_row(provider="anthropic", model_name="claude-opus")  # different model

    db.execute = _make_execute_mock([reg_row], [ov_row])

    entries = await repo.get_all_effective(db)

    assert entries[0]["overridden"] is False
    assert entries[0]["input_price_per_m"] == 5.0


# ---------------------------------------------------------------------------
# Override CRUD (mocked DB)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_create_override_calls_add_and_commit():
    repo = PricingRegistryRepo()
    db = AsyncMock()

    now = datetime.now(UTC)
    fake_override = MagicMock(spec=PricingOverride)
    fake_override.id = 42
    fake_override.is_active = True

    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock(side_effect=lambda obj: None)

    # Patch PricingOverride constructor to return our fake object
    with patch("app.repositories.pricing_registry_repo.PricingOverride", return_value=fake_override):
        override = await repo.create_override(db, {
            "provider": "anthropic",
            "model_name": "claude-3-opus",
            "input_price_per_m": 10.0,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        })

    db.add.assert_called_once_with(fake_override)
    db.commit.assert_called_once()
    assert override is fake_override


@pytest.mark.unit
@pytest.mark.asyncio
async def test_deactivate_override_returns_true_when_found():
    repo = PricingRegistryRepo()
    db = AsyncMock()

    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = 1  # found
    db.execute = AsyncMock(return_value=result_mock)
    db.commit = AsyncMock()

    result = await repo.deactivate_override(db, 1)
    assert result is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_deactivate_nonexistent_override_returns_false():
    repo = PricingRegistryRepo()
    db = AsyncMock()

    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = None  # not found
    db.execute = AsyncMock(return_value=result_mock)
    db.commit = AsyncMock()

    result = await repo.deactivate_override(db, 99999)
    assert result is False
