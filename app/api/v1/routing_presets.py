"""Routing presets API endpoints (Phase 2 ICP)."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.clickhouse import execute_query
from app.core.permissions import require_permission
from app.models.routing import RoutingConfig, RoutingRule
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember

router = APIRouter(prefix="/routing/presets", tags=["routing-presets"])


# Preset definitions — vertical-specific routing templates
ROUTING_PRESETS = [
    {
        "id": "sales-ai-draft-research",
        "name": "Sales AI — Draft vs Research",
        "description": (
            "Route draft generation (short outputs) to budget models, "
            "keep research/analysis on flagship models."
        ),
        "typical_savings_pct": 35,
        "feature_tags": ["draft", "research", "outreach", "email-draft"],
        "rules": [
            {
                "name": "Draft generation → budget model",
                "priority": 10,
                "max_tokens": 500,
                "target_model": "gpt-4o-mini",
                "target_provider": "openai",
                "description": "Short draft outputs routed to budget model",
            },
        ],
    },
    {
        "id": "fintech-template-analysis",
        "name": "Fintech — Template Analysis",
        "description": (
            "Route template-based document analysis to cheaper models, "
            "reserve expensive models for complex financial reasoning."
        ),
        "typical_savings_pct": 40,
        "feature_tags": ["template", "analysis", "report", "compliance"],
        "rules": [
            {
                "name": "Template analysis → mid-tier model",
                "priority": 10,
                "max_tokens": 1000,
                "target_model": "gpt-4.1-mini",
                "target_provider": "openai",
                "description": "Template-based analysis routed to mid-tier",
            },
        ],
    },
    {
        "id": "support-ai-simple-qa",
        "name": "Support AI — Simple Q&A",
        "description": (
            "Route simple FAQ-style questions to the cheapest models, "
            "escalate complex issues to flagship models."
        ),
        "typical_savings_pct": 50,
        "feature_tags": ["support", "faq", "helpdesk", "ticket", "chat"],
        "rules": [
            {
                "name": "Simple Q&A → nano model",
                "priority": 10,
                "max_tokens": 300,
                "target_model": "gpt-4.1-nano",
                "target_provider": "openai",
                "description": "Short FAQ responses routed to cheapest model",
            },
        ],
    },
    {
        "id": "code-ai-short-snippets",
        "name": "Code AI — Short Snippets",
        "description": (
            "Route short code generation requests (< 300 tokens) to a cheaper model. "
            "Ideal for autocomplete, inline suggestions, and quick snippet generation."
        ),
        "typical_savings_pct": 45,
        "feature_tags": ["code", "snippet", "autocomplete", "codegen", "inline-completion"],
        "rules": [
            {
                "name": "Short code snippets → budget model",
                "priority": 10,
                "max_tokens": 300,
                "target_model": "gpt-4o-mini",
                "target_provider": "openai",
                "description": "Short code snippets don't require full model capability",
            },
        ],
    },
]


class PresetResponse(BaseModel):
    id: str
    name: str
    description: str
    typical_savings_pct: int
    applicable: bool
    matching_features: list[str]


class PresetListResponse(BaseModel):
    presets: list[PresetResponse]


class ApplyPresetResponse(BaseModel):
    preset_id: str
    rules_created: int
    message: str


@router.get("", response_model=PresetListResponse)
@require_permission("settings:read")
async def list_routing_presets(
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
) -> PresetListResponse:
    """List routing presets with applicability check based on 7-day traffic."""
    # Check recent feature tags in traffic
    seven_days_ago = (datetime.now() - timedelta(days=7)).date()
    query = """
    SELECT DISTINCT feature
    FROM llm_requests
    WHERE workspace_id = {workspace_id:UInt32}
      AND toDate(timestamp) >= {start_date:Date}
      AND feature != ''
    """
    result = execute_query(
        query,
        {"workspace_id": workspace.id, "start_date": seven_days_ago},
    )
    active_features = {row[0] for row in result.result_rows} if result.row_count > 0 else set()

    presets = []
    for preset in ROUTING_PRESETS:
        matching = [f for f in preset["feature_tags"] if f in active_features]
        presets.append(PresetResponse(
            id=preset["id"],
            name=preset["name"],
            description=preset["description"],
            typical_savings_pct=preset["typical_savings_pct"],
            applicable=len(matching) > 0,
            matching_features=matching,
        ))

    return PresetListResponse(presets=presets)


@router.post("/{preset_id}/apply", response_model=ApplyPresetResponse)
@require_permission("settings:update")
async def apply_routing_preset(
    preset_id: str,
    workspace: Workspace = Depends(get_current_workspace),
    current_member: WorkspaceMember = Depends(get_current_member),
    db: AsyncSession = Depends(get_db),
) -> ApplyPresetResponse:
    """Apply a routing preset — creates custom routing rules from preset template."""
    # Find preset
    preset = next((p for p in ROUTING_PRESETS if p["id"] == preset_id), None)
    if not preset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preset '{preset_id}' not found",
        )

    # Ensure routing config exists
    result = await db.execute(
        select(RoutingConfig).where(RoutingConfig.workspace_id == workspace.id)
    )
    routing_config = result.scalar_one_or_none()
    if not routing_config:
        routing_config = RoutingConfig(
            workspace_id=workspace.id,
            enabled=True,
            dry_run=True,
            confidence_threshold=0.8,
        )
        db.add(routing_config)
        await db.flush()

    # Create rules from preset template
    rules_created = 0
    for rule_template in preset["rules"]:
        rule = RoutingRule(
            routing_config_id=routing_config.id,
            name=f"[Preset] {rule_template['name']}",
            priority=rule_template["priority"],
            max_tokens=rule_template.get("max_tokens"),
            min_tokens=rule_template.get("min_tokens"),
            target_model=rule_template["target_model"],
            target_provider=rule_template["target_provider"],
            description=rule_template.get("description", ""),
            is_active=True,
            is_builtin=False,
        )
        db.add(rule)
        rules_created += 1

    await db.commit()

    return ApplyPresetResponse(
        preset_id=preset_id,
        rules_created=rules_created,
        message=f"Applied preset '{preset['name']}' with {rules_created} rules (dry-run mode)",
    )
