"""Internal PII masking endpoints — consumed by preto-proxy.

No authentication required. Security is enforced at the network level
(VPC internal DNS; these paths are never exposed to the public internet).

BR-PII-02: on ANY exception, return the original text unmodified.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.deps import get_db
from app.services import pii_service, pii_rules_service

router = APIRouter(prefix="/internal/pii", tags=["internal-pii"])
logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────── Request / Response models


class ScanRequest(BaseModel):
    text: str
    workspace_id: int
    document_type: str | None = None
    feature_tag: str | None = None
    request_id: str | None = None


class ScanResponse(BaseModel):
    masked_text: str
    entities_detected: list[dict]
    entities_masked: list[str]
    pii_count: int


class DocumentRequest(BaseModel):
    base64_image: str
    workspace_id: int
    document_type: str | None = None
    feature_tag: str | None = None
    request_id: str | None = None


class DocumentResponse(BaseModel):
    masked_text: str
    entities_detected: list[dict]
    entities_masked: list[str]
    pii_count: int
    ocr_performed: bool


class HealthResponse(BaseModel):
    status: str             # "ok" | "degraded" | "error"
    presidio_ready: bool
    ocr_available: bool
    warnings: list[str]


# ──────────────────────────────────────────────────── Endpoints


@router.post("/scan-and-mask", response_model=ScanResponse)
async def scan_and_mask(body: ScanRequest) -> ScanResponse:
    """Scan text for PII and mask it according to workspace rules.

    Returns the original text on any exception (BR-PII-02).
    """
    try:
        from sqlalchemy.ext.asyncio import AsyncSession
        from app.core.database import AsyncSessionLocal
        from app.services.pii_rules_service import PIIRulesLoader, resolve_effective_rules
        from app.services.pii_audit_writer import PIIAuditEntry, write_audit_async
        from datetime import datetime

        async with AsyncSessionLocal() as db:
            loader = PIIRulesLoader(db)
            effective_rules = await resolve_effective_rules(
                workspace_id=body.workspace_id,
                document_type=body.document_type,
                feature_tag=body.feature_tag,
                db_rules_loader=loader,
            )

        result = pii_service.scan_and_mask(
            text=body.text,
            effective_rules=effective_rules,
            workspace_id=body.workspace_id,
        )

        # Fire-and-forget audit write
        if result.pii_count > 0 and body.request_id:
            entries = [
                PIIAuditEntry(
                    preto_request_id=body.request_id,
                    workspace_id=body.workspace_id,
                    entity_type=e["entity_type"],
                    entity_value_original="",   # not available post-masking
                    entity_value_masked=f"[{e['entity_type']}_REDACTED]",
                    confidence_score=e["score"],
                    masking_action=effective_rules.get(e["entity_type"], {}).get("action", "detect_only"),
                    rule_level="workspace",
                    masking_strategy=effective_rules.get(e["entity_type"], {}).get("strategy", "redact"),
                    document_type=body.document_type or "",
                    feature_tag=body.feature_tag or "",
                    timestamp=datetime.utcnow(),
                )
                for e in result.entities_detected
            ]
            write_audit_async(entries, body.request_id)

        return ScanResponse(
            masked_text=result.masked_text,
            entities_detected=result.entities_detected,
            entities_masked=result.entities_masked,
            pii_count=result.pii_count,
        )

    except Exception as exc:
        logger.warning("scan-and-mask error (workspace=%s): %s", body.workspace_id, exc)
        # BR-PII-02: return original on error
        return ScanResponse(
            masked_text=body.text,
            entities_detected=[],
            entities_masked=[],
            pii_count=0,
        )


@router.post("/extract-and-mask", response_model=DocumentResponse)
async def extract_and_mask(body: DocumentRequest) -> DocumentResponse:
    """Extract text from a base64-encoded document image and mask PII.

    Returns a placeholder on OCR failure (BR-PII-04: image never reaches LLM).
    """
    try:
        from app.core.database import AsyncSessionLocal
        from app.services.pii_rules_service import PIIRulesLoader, resolve_effective_rules

        async with AsyncSessionLocal() as db:
            loader = PIIRulesLoader(db)
            effective_rules = await resolve_effective_rules(
                workspace_id=body.workspace_id,
                document_type=body.document_type,
                feature_tag=body.feature_tag,
                db_rules_loader=loader,
            )

        result = pii_service.extract_and_mask_document(
            base64_image=body.base64_image,
            effective_rules=effective_rules,
            workspace_id=body.workspace_id,
        )

        return DocumentResponse(
            masked_text=result.masked_text,
            entities_detected=result.entities_detected,
            entities_masked=result.entities_masked,
            pii_count=result.pii_count,
            ocr_performed=result.ocr_performed,
        )

    except Exception as exc:
        logger.warning("extract-and-mask error (workspace=%s): %s", body.workspace_id, exc)
        return DocumentResponse(
            masked_text="[Document: Processing error. Content unavailable.]",
            entities_detected=[],
            entities_masked=[],
            pii_count=0,
            ocr_performed=False,
        )


@router.get("/health", response_model=HealthResponse)
async def pii_health() -> HealthResponse:
    """Health check for PII masking components.

    Returns 503 if Presidio is unavailable (critical path).
    Returns 200 with warnings if only OCR is unavailable (document masking degraded).
    """
    presidio_ready = pii_service.is_ready()
    ocr_available = pii_service.is_ocr_available()

    warnings = []
    if not ocr_available:
        warnings.append("OCR unavailable — document masking is disabled")

    if not presidio_ready:
        return JSONResponse(
            status_code=503,
            content=HealthResponse(
                status="error",
                presidio_ready=False,
                ocr_available=ocr_available,
                warnings=["Presidio engine not initialised"],
            ).model_dump(),
        )

    status = "ok" if not warnings else "degraded"
    return HealthResponse(
        status=status,
        presidio_ready=presidio_ready,
        ocr_available=ocr_available,
        warnings=warnings,
    )
