"""Repository for the dynamic pricing registry tables."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pricing import ModelPricingRegistry, PricingOverride, PricingSyncLog

# Fields from PricingOverride that supersede the registry when non-NULL
_OVERRIDABLE_FIELDS = (
    "input_price_per_m",
    "output_price_per_m",
    "char_price_per_m",
    "context_window",
    "max_output_tokens",
)


class PricingRegistryRepo:
    """Data-access layer for model_pricing_registry, pricing_overrides, pricing_sync_log."""

    # ── Registry queries ────────────────────────────────────────────────────

    async def get_all_effective(
        self, db: AsyncSession
    ) -> list[dict[str, Any]]:
        """
        Return the effective (merged) pricing for every model in the registry.

        For each model, non-NULL override fields supersede the registry value.
        Returns a list of dicts ready to be fed into PricingRegistryEntryOut.
        """
        # Load all registry entries
        result = await db.execute(select(ModelPricingRegistry))
        registry_rows = result.scalars().all()

        # Load all active overrides indexed by (provider, model_name)
        ov_result = await db.execute(
            select(PricingOverride).where(PricingOverride.is_active.is_(True))
        )
        overrides: dict[tuple[str, str], PricingOverride] = {
            (o.provider, o.model_name): o for o in ov_result.scalars().all()
        }

        merged: list[dict[str, Any]] = []
        for row in registry_rows:
            entry: dict[str, Any] = {
                "provider": row.provider,
                "model_name": row.model_name,
                "input_price_per_m": row.input_price_per_m,
                "output_price_per_m": row.output_price_per_m,
                "char_price_per_m": row.char_price_per_m,
                "context_window": row.context_window,
                "max_output_tokens": row.max_output_tokens,
                "supports_function_calling": row.supports_function_calling,
                "supports_vision": row.supports_vision,
                "supports_streaming": row.supports_streaming,
                "supports_response_schema": row.supports_response_schema,
                "supports_reasoning": row.supports_reasoning,
                "supports_prompt_caching": row.supports_prompt_caching,
                # Gap 3.2: Context-length tiered pricing
                "long_context_input_cost_per_m": row.long_context_input_cost_per_m,
                "long_context_output_cost_per_m": row.long_context_output_cost_per_m,
                "long_context_threshold_tokens": row.long_context_threshold_tokens,
                "overridden": False,
                "updated_at": row.updated_at,
            }

            ov = overrides.get((row.provider, row.model_name))
            if ov is not None:
                for field in _OVERRIDABLE_FIELDS:
                    ov_val = getattr(ov, field, None)
                    if ov_val is not None:
                        entry[field] = ov_val
                entry["overridden"] = True
                # Use the most recent updated_at for ETag purposes
                if ov.updated_at > entry["updated_at"]:
                    entry["updated_at"] = ov.updated_at

            merged.append(entry)

        return merged

    async def get_etag(self, db: AsyncSession) -> str:
        """
        Compute an ETag from the latest updated_at across both tables.
        O(1) — single SQL MAX per table, no full table scan.
        """
        reg_max = await db.scalar(select(func.max(ModelPricingRegistry.updated_at)))
        ov_max = await db.scalar(
            select(func.max(PricingOverride.updated_at)).where(
                PricingOverride.is_active.is_(True)
            )
        )

        candidates = [t for t in (reg_max, ov_max) if t is not None]
        if not candidates:
            # Empty registry — use a stable sentinel
            return "empty"

        max_ts = max(candidates)
        return hashlib.sha256(str(max_ts).encode()).hexdigest()[:16]

    # ── Upsert from LiteLLM ─────────────────────────────────────────────────

    async def upsert_from_litellm(
        self,
        db: AsyncSession,
        entries: list[dict[str, Any]],
    ) -> tuple[int, int, int]:
        """
        Bulk-upsert entries into model_pricing_registry.

        Conflict target: litellm_key (unique).
        Only updates the row when a pricing or capability field actually changed.

        Returns (added, updated, unchanged).
        """
        if not entries:
            return 0, 0, 0

        now = datetime.now(UTC)

        # Fetch existing rows keyed by litellm_key to diff against
        existing_result = await db.execute(
            select(
                ModelPricingRegistry.litellm_key,
                ModelPricingRegistry.input_price_per_m,
                ModelPricingRegistry.output_price_per_m,
                ModelPricingRegistry.char_price_per_m,
                ModelPricingRegistry.context_window,
                ModelPricingRegistry.max_output_tokens,
                ModelPricingRegistry.supports_function_calling,
                ModelPricingRegistry.supports_vision,
                ModelPricingRegistry.supports_streaming,
                ModelPricingRegistry.supports_response_schema,
                ModelPricingRegistry.supports_reasoning,
                ModelPricingRegistry.supports_prompt_caching,
                ModelPricingRegistry.long_context_input_cost_per_m,
                ModelPricingRegistry.long_context_output_cost_per_m,
                ModelPricingRegistry.long_context_threshold_tokens,
            )
        )
        existing: dict[str, dict] = {
            r.litellm_key: r._asdict() for r in existing_result.all()
        }

        added = updated = unchanged = 0
        now_iso = now

        for entry in entries:
            key = entry["litellm_key"]
            if key in existing:
                # Check if anything changed
                old = existing[key]
                changed = any(
                    entry.get(f) != old.get(f)
                    for f in (
                        "input_price_per_m", "output_price_per_m", "char_price_per_m",
                        "context_window", "max_output_tokens",
                        "supports_function_calling", "supports_vision",
                        "supports_streaming", "supports_response_schema",
                        "supports_reasoning", "supports_prompt_caching",
                        "long_context_input_cost_per_m", "long_context_output_cost_per_m",
                        "long_context_threshold_tokens",
                    )
                )
                if changed:
                    updated += 1
                    entry["updated_at"] = now_iso
                else:
                    unchanged += 1
                    # Still write the row to refresh updated_at would be wasteful;
                    # skip unchanged rows entirely for efficiency
                    continue
            else:
                added += 1
                entry["created_at"] = now_iso
                entry["updated_at"] = now_iso

            stmt = (
                pg_insert(ModelPricingRegistry)
                .values(**{k: v for k, v in entry.items() if k != "litellm_key" or True})
                .on_conflict_do_update(
                    index_elements=["litellm_key"],
                    set_={
                        "provider": entry["provider"],
                        "model_name": entry["model_name"],
                        "input_price_per_m": entry["input_price_per_m"],
                        "output_price_per_m": entry["output_price_per_m"],
                        "char_price_per_m": entry.get("char_price_per_m"),
                        "context_window": entry.get("context_window"),
                        "max_output_tokens": entry.get("max_output_tokens"),
                        "supports_function_calling": entry.get("supports_function_calling", False),
                        "supports_vision": entry.get("supports_vision", False),
                        "supports_streaming": entry.get("supports_streaming", True),
                        "supports_response_schema": entry.get("supports_response_schema", False),
                        "supports_reasoning": entry.get("supports_reasoning", False),
                        "supports_prompt_caching": entry.get("supports_prompt_caching", False),
                        "source_url": entry.get("source_url"),
                        "litellm_raw": entry.get("litellm_raw"),
                        # Gap 3.2: long-context tiered pricing fields
                        "long_context_input_cost_per_m": entry.get("long_context_input_cost_per_m"),
                        "long_context_output_cost_per_m": entry.get("long_context_output_cost_per_m"),
                        "long_context_threshold_tokens": entry.get("long_context_threshold_tokens"),
                        "updated_at": now_iso,
                    },
                )
            )
            await db.execute(stmt)

        await db.commit()
        return added, updated, unchanged

    # ── Override CRUD ───────────────────────────────────────────────────────

    async def create_override(
        self, db: AsyncSession, data: dict[str, Any]
    ) -> PricingOverride:
        override = PricingOverride(**data)
        db.add(override)
        await db.commit()
        await db.refresh(override)
        return override

    async def list_overrides(self, db: AsyncSession) -> list[PricingOverride]:
        result = await db.execute(
            select(PricingOverride)
            .where(PricingOverride.is_active.is_(True))
            .order_by(PricingOverride.created_at.desc())
        )
        return result.scalars().all()

    async def deactivate_override(self, db: AsyncSession, override_id: int) -> bool:
        result = await db.execute(
            update(PricingOverride)
            .where(PricingOverride.id == override_id, PricingOverride.is_active.is_(True))
            .values(is_active=False, updated_at=datetime.now(UTC))
            .returning(PricingOverride.id)
        )
        await db.commit()
        return result.scalar_one_or_none() is not None

    # ── Sync log ────────────────────────────────────────────────────────────

    async def create_sync_log(
        self, db: AsyncSession, sync_type: str
    ) -> PricingSyncLog:
        log = PricingSyncLog(
            sync_type=sync_type,
            status="running",
            started_at=datetime.now(UTC),
        )
        db.add(log)
        await db.commit()
        await db.refresh(log)
        return log

    async def finish_sync_log(
        self,
        db: AsyncSession,
        log_id: int,
        status: str,
        added: int = 0,
        updated: int = 0,
        unchanged: int = 0,
        error_message: str | None = None,
        source_etag: str | None = None,
    ) -> None:
        await db.execute(
            update(PricingSyncLog)
            .where(PricingSyncLog.id == log_id)
            .values(
                status=status,
                models_added=added,
                models_updated=updated,
                models_unchanged=unchanged,
                error_message=error_message,
                source_etag=source_etag,
                finished_at=datetime.now(UTC),
            )
        )
        await db.commit()

    async def get_last_sync(
        self, db: AsyncSession, sync_type: str
    ) -> PricingSyncLog | None:
        result = await db.execute(
            select(PricingSyncLog)
            .where(PricingSyncLog.sync_type == sync_type)
            .order_by(PricingSyncLog.started_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def list_sync_logs(
        self, db: AsyncSession, limit: int = 50
    ) -> list[PricingSyncLog]:
        result = await db.execute(
            select(PricingSyncLog)
            .order_by(PricingSyncLog.started_at.desc())
            .limit(limit)
        )
        return result.scalars().all()
