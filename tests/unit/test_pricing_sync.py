"""
Unit tests for app/services/pricing_sync.py and app/services/pricing_validator.py.

These tests mock all I/O (httpx, DB) so they run without a database.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.pricing_sync import (
    PricingSyncService,
    _map_entry,
    _model_name_from_key,
    _normalize_provider,
)
from app.services.pricing_validator import validate_entries


# ---------------------------------------------------------------------------
# _map_entry — unit tests (no I/O, no DB)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_map_entry_skips_sample_spec():
    result = _map_entry("sample_spec", {"litellm_provider": "openai"})
    assert result is None


@pytest.mark.unit
def test_map_entry_skips_entries_with_no_pricing():
    raw = {"litellm_provider": "openai"}  # no input_cost_per_token, no char pricing
    result = _map_entry("gpt-4o", raw)
    assert result is None


@pytest.mark.unit
def test_map_entry_price_unit_conversion():
    """Critical: LiteLLM per-token × 1_000_000 == stored per-1M."""
    raw = {
        "litellm_provider": "openai",
        "input_cost_per_token": 0.0000025,    # $2.50/1M
        "output_cost_per_token": 0.000010,    # $10.00/1M
        "max_input_tokens": 128000,
        "max_output_tokens": 4096,
    }
    result = _map_entry("gpt-4o", raw)
    assert result is not None
    assert abs(result["input_price_per_m"] - 2.5) < 1e-6
    assert abs(result["output_price_per_m"] - 10.0) < 1e-6


@pytest.mark.unit
def test_map_entry_char_pricing_converted():
    """TTS char-based pricing is also converted to per-1M."""
    raw = {
        "litellm_provider": "openai",
        "input_cost_per_character": 0.000015,  # $15/1M chars
    }
    result = _map_entry("openai/tts-1", raw)
    assert result is not None
    assert abs(result["char_price_per_m"] - 15.0) < 1e-6


@pytest.mark.unit
def test_map_entry_provider_normalisation():
    """vertex_ai → google; nvidia_nim → nvidia."""
    raw_vertex = {
        "litellm_provider": "vertex_ai",
        "input_cost_per_token": 0.0000005,
        "output_cost_per_token": 0.0000015,
    }
    result = _map_entry("vertex_ai/gemini-pro", raw_vertex)
    assert result is not None
    assert result["provider"] == "google"

    raw_nvidia = {
        "litellm_provider": "nvidia_nim",
        "input_cost_per_token": 0.000001,
        "output_cost_per_token": 0.000002,
    }
    result = _map_entry("nvidia_nim/llama-3-70b", raw_nvidia)
    assert result is not None
    assert result["provider"] == "nvidia"


@pytest.mark.unit
def test_map_entry_model_name_strips_provider_prefix():
    """Model name is extracted after '/' in the litellm_key."""
    raw = {
        "litellm_provider": "anthropic",
        "input_cost_per_token": 0.000003,
        "output_cost_per_token": 0.000015,
    }
    result = _map_entry("anthropic/claude-sonnet-4-5-20250929", raw)
    assert result is not None
    assert result["model_name"] == "claude-sonnet-4-5-20250929"
    assert result["litellm_key"] == "anthropic/claude-sonnet-4-5-20250929"


@pytest.mark.unit
def test_map_entry_capabilities_booleans():
    raw = {
        "litellm_provider": "openai",
        "input_cost_per_token": 0.000005,
        "output_cost_per_token": 0.000015,
        "supports_function_calling": True,
        "supports_vision": True,
        "supports_streaming": True,
        "supports_response_schema": False,
    }
    result = _map_entry("gpt-4o", raw)
    assert result is not None
    assert result["supports_function_calling"] is True
    assert result["supports_vision"] is True
    assert result["supports_response_schema"] is False


# ---------------------------------------------------------------------------
# validate_entries
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_validate_entries_rejects_negative_price():
    entries = [
        {
            "litellm_key": "bad-model",
            "input_price_per_m": -1.0,
            "output_price_per_m": 10.0,
        }
    ]
    result = validate_entries(entries)
    assert len(result.valid) == 0
    assert len(result.rejected) == 1
    assert any("negative" in w for w in result.warnings)


@pytest.mark.unit
def test_validate_entries_rejects_price_exceeding_sanity_limit():
    """Price > $10M/1M tokens is likely a per-token vs per-1M unit error."""
    entries = [
        {
            "litellm_key": "unit-error-model",
            "input_price_per_m": 20_000_000.0,  # clearly wrong
            "output_price_per_m": 10.0,
        }
    ]
    result = validate_entries(entries)
    assert len(result.rejected) == 1
    assert any("sanity limit" in w for w in result.warnings)


@pytest.mark.unit
def test_validate_entries_rejects_oversized_context_window():
    entries = [
        {
            "litellm_key": "big-ctx",
            "input_price_per_m": 1.0,
            "output_price_per_m": 2.0,
            "context_window": 20_000_000,  # > 10M limit
        }
    ]
    result = validate_entries(entries)
    assert len(result.rejected) == 1


@pytest.mark.unit
def test_validate_entries_warns_on_zero_price_but_passes():
    entries = [
        {
            "litellm_key": "free-model",
            "input_price_per_m": 0.0,
            "output_price_per_m": 0.0,
        }
    ]
    result = validate_entries(entries)
    assert len(result.valid) == 1
    assert len(result.rejected) == 0
    # Should emit a warning about zero price
    assert any("0" in w for w in result.warnings)


@pytest.mark.unit
def test_validate_entries_passes_valid_entry():
    entries = [
        {
            "litellm_key": "openai/gpt-4o",
            "input_price_per_m": 2.5,
            "output_price_per_m": 10.0,
            "context_window": 128000,
        }
    ]
    result = validate_entries(entries)
    assert len(result.valid) == 1
    assert len(result.rejected) == 0


# ---------------------------------------------------------------------------
# PricingSyncService.sync_from_litellm — mocked HTTP + DB
# ---------------------------------------------------------------------------


def _make_mock_repo(*, last_etag: str | None = None) -> MagicMock:
    repo = MagicMock()
    sync_log = MagicMock()
    sync_log.id = 1
    repo.create_sync_log = AsyncMock(return_value=sync_log)
    repo.finish_sync_log = AsyncMock()
    repo.upsert_from_litellm = AsyncMock(return_value=(5, 2, 0))

    last_log = MagicMock() if last_etag else None
    if last_log:
        last_log.status = "success"
        last_log.source_etag = last_etag
    repo.get_last_sync = AsyncMock(return_value=last_log)
    return repo


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sync_from_litellm_304_skips_upsert():
    """When LiteLLM returns 304, upsert_from_litellm is NOT called."""
    mock_repo = _make_mock_repo(last_etag="abc123")
    service = PricingSyncService(repo=mock_repo)
    db = AsyncMock()

    mock_response = MagicMock()
    mock_response.status_code = 304

    with patch("app.services.pricing_sync.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        await service.sync_from_litellm(db)

    mock_repo.upsert_from_litellm.assert_not_called()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sync_from_litellm_200_calls_upsert():
    """When LiteLLM returns 200, parsed entries are upserted."""
    mock_repo = _make_mock_repo()
    service = PricingSyncService(repo=mock_repo)
    db = AsyncMock()

    litellm_payload = {
        "gpt-4o": {
            "litellm_provider": "openai",
            "input_cost_per_token": 0.000005,
            "output_cost_per_token": 0.000015,
            "max_input_tokens": 128000,
        },
        "sample_spec": {"litellm_provider": "openai"},  # should be skipped
    }

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = litellm_payload
    mock_response.headers = {"ETag": "newetag123"}
    mock_response.raise_for_status = MagicMock()

    with patch("app.services.pricing_sync.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        await service.sync_from_litellm(db)

    mock_repo.upsert_from_litellm.assert_called_once()
    # Only the gpt-4o entry should be passed (sample_spec filtered)
    entries_arg = mock_repo.upsert_from_litellm.call_args[0][1]
    assert len(entries_arg) == 1
    assert entries_arg[0]["litellm_key"] == "gpt-4o"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sync_from_litellm_sends_if_none_match_when_etag_present():
    """If-None-Match header is sent when a prior sync ETag exists."""
    mock_repo = _make_mock_repo(last_etag="prev-etag")
    service = PricingSyncService(repo=mock_repo)
    db = AsyncMock()

    mock_response = MagicMock()
    mock_response.status_code = 304

    captured_headers: dict[str, str] = {}

    async def fake_get(url: str, headers: dict[str, str] | None = None, **kwargs: Any) -> MagicMock:
        if headers:
            captured_headers.update(headers)
        return mock_response

    with patch("app.services.pricing_sync.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = fake_get
        mock_client_cls.return_value = mock_client

        await service.sync_from_litellm(db)

    assert "If-None-Match" in captured_headers
    assert captured_headers["If-None-Match"] == "prev-etag"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_sync_from_litellm_records_failure_on_http_error():
    """Network errors cause the sync log to be finished with status='failed'."""
    mock_repo = _make_mock_repo()
    service = PricingSyncService(repo=mock_repo)
    db = AsyncMock()

    with patch("app.services.pricing_sync.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=Exception("network error"))
        mock_client_cls.return_value = mock_client

        with pytest.raises(Exception, match="network error"):
            await service.sync_from_litellm(db)

    mock_repo.finish_sync_log.assert_called_once()
    call_kwargs = mock_repo.finish_sync_log.call_args
    assert call_kwargs[0][2] == "failed" or call_kwargs[1].get("status") == "failed"


# ---------------------------------------------------------------------------
# validate_against_openrouter — never writes prices
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
async def test_validate_against_openrouter_never_modifies_prices():
    """
    Even when OpenRouter shows large discrepancies, upsert_from_litellm
    must never be called during validation.
    """
    mock_repo = _make_mock_repo()
    service = PricingSyncService(repo=mock_repo)
    db = AsyncMock()

    openrouter_payload = {
        "data": [
            {
                "id": "openai/gpt-4o",
                "pricing": {"prompt": "0.000001", "completion": "0.000003"},  # differs hugely
            }
        ]
    }
    registry_entries = [
        {
            "provider": "openai",
            "model_name": "gpt-4o",
            "input_price_per_m": 5.0,
            "output_price_per_m": 15.0,
            "char_price_per_m": None,
            "context_window": 128000,
            "max_output_tokens": 4096,
            "supports_function_calling": True,
            "supports_vision": True,
            "supports_streaming": True,
            "supports_response_schema": False,
            "supports_reasoning": False,
            "supports_prompt_caching": False,
            "overridden": False,
            "updated_at": None,
        }
    ]
    mock_repo.get_all_effective = AsyncMock(return_value=registry_entries)

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = openrouter_payload
    mock_response.raise_for_status = MagicMock()

    with patch("app.services.pricing_sync.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        await service.validate_against_openrouter(db)

    mock_repo.upsert_from_litellm.assert_not_called()
