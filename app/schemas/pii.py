"""Pydantic schemas for PII masking rules, document types, and audit entries."""

from datetime import datetime

from pydantic import BaseModel, Field


# ──────────────────────────────────────────────── Entity rule schemas


class EntityRuleConfig(BaseModel):
    """Configuration for a single PII entity type within a masking rule."""

    action: str = Field(
        default="detect_only",
        description="redact | hash | partial_mask | detect_only | ignore",
    )
    strategy: str = Field(
        default="redact",
        description="redact | hash | partial_mask (used when action != detect_only/ignore)",
    )
    confidence_threshold: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Skip detection below this confidence score (BR-PII-07)",
    )


# ──────────────────────────────────────────────── PII masking rule schemas


class PIIMaskingRuleCreate(BaseModel):
    rule_level: str = Field(description="workspace | document_type | feature_tag")
    scope_value: str | None = Field(
        default=None,
        description="Document type key or feature tag; null for workspace level",
    )
    entity_rules: dict[str, EntityRuleConfig] = Field(
        default_factory=dict,
        description="Map of entity type → rule config",
    )


class PIIMaskingRuleUpdate(BaseModel):
    entity_rules: dict[str, EntityRuleConfig]


class PIIMaskingRuleOut(BaseModel):
    id: int
    workspace_id: int
    rule_level: str
    scope_value: str | None
    entity_rules: dict | None
    created_by: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────── Document type schemas


class DocumentTypeCreate(BaseModel):
    type_key: str = Field(max_length=50, description="Unique slug, e.g. 'salary_slip'")
    display_name: str = Field(max_length=255)


class DocumentTypeOut(BaseModel):
    id: int
    workspace_id: int
    type_key: str
    display_name: str
    is_predefined: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ──────────────────────────────────────────────── Audit log schemas


class PIIAuditParams(BaseModel):
    start_date: datetime | None = None
    end_date: datetime | None = None
    entity_type: str | None = None
    document_type: str | None = None
    feature_tag: str | None = None
    masking_action: str | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=200)


class PIIAuditRow(BaseModel):
    audit_id: str
    preto_request_id: str
    workspace_id: int
    timestamp: datetime
    entity_type: str
    entity_value_masked: str
    confidence_score: float
    masking_action: str
    rule_level: str
    masking_strategy: str
    document_type: str
    feature_tag: str
    ocr_performed: bool
