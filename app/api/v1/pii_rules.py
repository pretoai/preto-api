"""PII masking rules CRUD + audit log endpoints (Phase 3.1).

Plan tier enforcement (BR-PII-12 to BR-PII-15):
  Free     — text masking only, document masking disabled (0 custom doc types)
  Pro      — up to 5 custom document types
  Business — up to 20 custom document types
  Scale    — unlimited custom document types
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.clickhouse import execute_query
from app.core.constants import PlanTier
from app.core.permissions import require_permission
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.repositories.pii_masking_repo import PIIMaskingRepo
from app.schemas.pii import (
    DocumentTypeCreate,
    DocumentTypeOut,
    PIIAuditRow,
    PIIMaskingRuleCreate,
    PIIMaskingRuleOut,
    PIIMaskingRuleUpdate,
)
from app.services.pii_rules_service import invalidate_workspace_rules

router = APIRouter(prefix="/workspaces/{workspace_id}/pii", tags=["pii-masking"])
logger = logging.getLogger(__name__)

# Plan tier limits for custom document types (BR-PII-12 to BR-PII-15)
_CUSTOM_DOCTYPE_LIMITS: dict[str, int] = {
    PlanTier.FREE: 0,
    PlanTier.PRO: 5,
    PlanTier.BUSINESS: 20,
    PlanTier.SCALE: -1,  # unlimited
}


# ──────────────────────────────────────────────────── PII Masking Rules


@router.get("/rules", response_model=list[PIIMaskingRuleOut])
@require_permission("settings:read")
async def list_pii_rules(
    workspace_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[PIIMaskingRuleOut]:
    repo = PIIMaskingRepo(db)
    rules = await repo.list_rules(workspace.id)
    return [PIIMaskingRuleOut.model_validate(r) for r in rules]


@router.post("/rules", response_model=PIIMaskingRuleOut, status_code=status.HTTP_201_CREATED)
@require_permission("settings:update")
async def create_pii_rule(
    workspace_id: int,
    body: PIIMaskingRuleCreate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> PIIMaskingRuleOut:
    repo = PIIMaskingRepo(db)
    rule = await repo.upsert_rule(
        workspace_id=workspace.id,
        level=body.rule_level,
        scope_value=body.scope_value,
        entity_rules={k: v.model_dump() for k, v in body.entity_rules.items()},
        created_by=current_member.user_id,
    )
    await db.commit()
    await invalidate_workspace_rules(workspace.id)
    return PIIMaskingRuleOut.model_validate(rule)


@router.put("/rules/{rule_id}", response_model=PIIMaskingRuleOut)
@require_permission("settings:update")
async def update_pii_rule(
    workspace_id: int,
    rule_id: int,
    body: PIIMaskingRuleUpdate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> PIIMaskingRuleOut:
    from sqlalchemy import and_, select

    from app.models.pii_masking import PIIMaskingRule

    result = await db.execute(
        select(PIIMaskingRule).where(
            and_(PIIMaskingRule.id == rule_id, PIIMaskingRule.workspace_id == workspace.id)
        )
    )
    rule = result.scalar_one_or_none()
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found")

    rule.entity_rules = {k: v.model_dump() for k, v in body.entity_rules.items()}
    await db.commit()
    await db.refresh(rule)
    await invalidate_workspace_rules(workspace.id)
    return PIIMaskingRuleOut.model_validate(rule)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
@require_permission("settings:update")
async def delete_pii_rule(
    workspace_id: int,
    rule_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> None:
    repo = PIIMaskingRepo(db)
    deleted = await repo.delete_rule(workspace.id, rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Rule not found")
    await db.commit()
    await invalidate_workspace_rules(workspace.id)


# ──────────────────────────────────────────────────── Document Types


@router.get("/document-types", response_model=list[DocumentTypeOut])
@require_permission("settings:read")
async def list_document_types(
    workspace_id: int,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentTypeOut]:
    repo = PIIMaskingRepo(db)
    doc_types = await repo.list_document_types(workspace.id)
    return [DocumentTypeOut.model_validate(dt) for dt in doc_types]


@router.post(
    "/document-types", response_model=DocumentTypeOut, status_code=status.HTTP_201_CREATED
)
@require_permission("settings:update")
async def create_document_type(
    workspace_id: int,
    body: DocumentTypeCreate,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DocumentTypeOut:
    # Plan tier enforcement — BR-PII-12 to BR-PII-15
    limit = _CUSTOM_DOCTYPE_LIMITS.get(workspace.plan, 0)
    if limit == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Your plan does not support custom document types. Upgrade to Pro or higher.",
        )

    repo = PIIMaskingRepo(db)

    if limit > 0:  # -1 means unlimited (Scale tier)
        current_count = await repo.count_custom_document_types(workspace.id)
        if current_count >= limit:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Your plan allows up to {limit} custom document types. "
                    f"You have {current_count}. Upgrade to unlock more."
                ),
            )

    # Check for duplicate type_key
    existing = await repo.get_document_type(workspace.id, body.type_key)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document type '{body.type_key}' already exists.",
        )

    doc_type = await repo.create_document_type(
        workspace_id=workspace.id,
        type_key=body.type_key,
        display_name=body.display_name,
        is_predefined=False,
    )
    await db.commit()
    return DocumentTypeOut.model_validate(doc_type)


@router.delete("/document-types/{type_key}", status_code=status.HTTP_204_NO_CONTENT)
@require_permission("settings:update")
async def delete_document_type(
    workspace_id: int,
    type_key: str,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> None:
    repo = PIIMaskingRepo(db)
    deleted = await repo.delete_document_type(workspace.id, type_key)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Document type not found or is a predefined type that cannot be deleted.",
        )
    await db.commit()


# ──────────────────────────────────────────────────── PII Audit Log


@router.get("/audit", response_model=list[PIIAuditRow])
@require_permission("logs:read")
async def get_pii_audit_log(
    workspace_id: int,
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    document_type: str | None = Query(default=None),
    feature_tag: str | None = Query(default=None),
    masking_action: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[PIIAuditRow]:
    conditions = ["workspace_id = {workspace_id:UInt32}"]
    params: dict = {"workspace_id": workspace.id}

    if start_date:
        conditions.append("timestamp >= {start_date:DateTime}")
        params["start_date"] = start_date
    if end_date:
        conditions.append("timestamp <= {end_date:DateTime}")
        params["end_date"] = end_date
    if entity_type:
        conditions.append("entity_type = {entity_type:String}")
        params["entity_type"] = entity_type
    if document_type:
        conditions.append("document_type = {document_type:String}")
        params["document_type"] = document_type
    if feature_tag:
        conditions.append("feature_tag = {feature_tag:String}")
        params["feature_tag"] = feature_tag
    if masking_action:
        conditions.append("masking_action = {masking_action:String}")
        params["masking_action"] = masking_action

    offset = (page - 1) * page_size
    params["limit"] = page_size
    params["offset"] = offset

    where_clause = " AND ".join(conditions)
    query = f"""
        SELECT
            toString(audit_id)     AS audit_id,
            preto_request_id,
            workspace_id,
            timestamp,
            entity_type,
            entity_value_masked,
            confidence_score,
            masking_action,
            rule_level,
            masking_strategy,
            document_type,
            feature_tag,
            ocr_performed
        FROM pii_masking_audit
        WHERE {where_clause}
        ORDER BY timestamp DESC
        LIMIT {{limit:UInt32}}
        OFFSET {{offset:UInt32}}
    """

    rows = execute_query(query, params)
    return [
        PIIAuditRow(
            audit_id=row[0],
            preto_request_id=row[1],
            workspace_id=row[2],
            timestamp=row[3],
            entity_type=row[4],
            entity_value_masked=row[5],
            confidence_score=float(row[6]),
            masking_action=row[7],
            rule_level=row[8],
            masking_strategy=row[9],
            document_type=row[10],
            feature_tag=row[11],
            ocr_performed=bool(row[12]),
        )
        for row in (rows or [])
    ]
