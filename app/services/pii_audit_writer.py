"""Async PII audit trail writer.

Writes one audit row per detected entity to the pii_masking_audit ClickHouse table.
Uses asyncio.create_task so audit writes never block the request path.
Original entity values are AES-256 encrypted before storage.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime

from app.core.clickhouse import get_clickhouse_client
from app.core.security import encrypt_api_key

logger = logging.getLogger(__name__)


@dataclass
class PIIAuditEntry:
    preto_request_id: str
    workspace_id: int
    entity_type: str
    entity_value_original: str   # plaintext — will be encrypted before storage
    entity_value_masked: str
    confidence_score: float
    masking_action: str           # redact | hash | partial_mask | detect_only
    rule_level: str               # workspace | document_type | feature_tag
    masking_strategy: str         # redact | hash | partial_mask
    document_type: str = ""
    feature_tag: str = ""
    ocr_performed: bool = False
    timestamp: datetime | None = None


def write_audit_async(entries: list[PIIAuditEntry], request_id: str) -> None:
    """Fire-and-forget audit write. Safe to call from any async context."""
    if not entries:
        return
    try:
        loop = asyncio.get_event_loop()
        loop.create_task(_write_batch(entries, request_id))
    except RuntimeError:
        # No running event loop (e.g., in tests) — skip silently
        pass


async def _write_batch(entries: list[PIIAuditEntry], request_id: str) -> None:
    try:
        client = get_clickhouse_client()
        rows = []
        for e in entries:
            # Encrypt original value; fall back to empty string on encryption failure
            try:
                encrypted = encrypt_api_key(e.entity_value_original) if e.entity_value_original else ""
            except Exception:
                encrypted = ""

            rows.append({
                "preto_request_id": e.preto_request_id,
                "workspace_id": e.workspace_id,
                "timestamp": e.timestamp or datetime.utcnow(),
                "entity_type": e.entity_type,
                "entity_value_masked": e.entity_value_masked,
                "entity_value_encrypted": encrypted,
                "confidence_score": float(e.confidence_score),
                "masking_action": e.masking_action,
                "rule_level": e.rule_level,
                "masking_strategy": e.masking_strategy,
                "document_type": e.document_type or "",
                "feature_tag": e.feature_tag or "",
                "ocr_performed": 1 if e.ocr_performed else 0,
            })

        client.insert("pii_masking_audit", rows)
    except Exception as exc:
        logger.warning("PII audit write failed: %s (request_id=%s)", exc, request_id)
        # Non-fatal — BR-PII-02: audit failure must not affect request flow
