"""Guardrails endpoints — PII masking and content filtering config (WS11)."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.permissions import require_permission
from app.models.guardrail import GuardrailConfig
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember

router = APIRouter(prefix="/guardrails", tags=["guardrails"])


# --------------- Schemas ---------------


class GuardrailConfigResponse(BaseModel):
    pii_masking_enabled: bool
    blocked_topics: list[str] | None = None
    custom_rules_json: dict | None = None


class GuardrailConfigUpdate(BaseModel):
    pii_masking_enabled: bool | None = None
    blocked_topics: list[str] | None = None
    custom_rules_json: dict | None = None


# --------------- Helpers ---------------


async def _get_or_create_config(
    db: AsyncSession, workspace_id: int
) -> GuardrailConfig:
    """Fetch the guardrail config for a workspace, creating a default if absent."""
    result = await db.execute(
        select(GuardrailConfig).where(
            GuardrailConfig.workspace_id == workspace_id
        )
    )
    config = result.scalar_one_or_none()
    if config is None:
        config = GuardrailConfig(
            workspace_id=workspace_id,
            pii_masking_enabled=False,
            blocked_topics=None,
            custom_rules_json=None,
        )
        db.add(config)
        await db.flush()
    return config


# --------------- Endpoints ---------------


@router.get(
    "/config",
    response_model=GuardrailConfigResponse,
    summary="Get guardrail config (WS11)",
    description="Get PII masking and content filtering settings for the current workspace.",
)
@require_permission("settings:read")
async def get_guardrail_config(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> GuardrailConfigResponse:
    """Get guardrail configuration for the workspace."""
    config = await _get_or_create_config(db, workspace.id)
    await db.commit()
    return GuardrailConfigResponse(
        pii_masking_enabled=config.pii_masking_enabled,
        blocked_topics=config.blocked_topics,
        custom_rules_json=config.custom_rules_json,
    )


@router.put(
    "/config",
    response_model=GuardrailConfigResponse,
    summary="Update guardrail config (WS11)",
    description="Update PII masking and content filtering settings.",
)
@require_permission("settings:update")
async def update_guardrail_config(
    request: GuardrailConfigUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> GuardrailConfigResponse:
    """Update guardrail configuration for the workspace."""
    config = await _get_or_create_config(db, workspace.id)

    if request.pii_masking_enabled is not None:
        config.pii_masking_enabled = request.pii_masking_enabled
    if request.blocked_topics is not None:
        config.blocked_topics = request.blocked_topics
    if request.custom_rules_json is not None:
        config.custom_rules_json = request.custom_rules_json

    await db.commit()

    return GuardrailConfigResponse(
        pii_masking_enabled=config.pii_masking_enabled,
        blocked_topics=config.blocked_topics,
        custom_rules_json=config.custom_rules_json,
    )
