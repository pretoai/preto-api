"""Core PII scanning and masking service.

Uses Microsoft Presidio (AnalyzerEngine + AnonymizerEngine) with custom Indian PII
recognizers. EasyOCR is used for document image text extraction.

IMPORTANT — cold start:
  Both the Presidio engines and the EasyOCR reader MUST be initialised at app startup
  (not lazily) to avoid 10-30s cold-start latency on the first request.
  Call `init_pii_service()` from the FastAPI lifespan startup event.
"""

from __future__ import annotations

import base64
import hashlib
import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# Module-level singletons — set during app startup via init_pii_service()
_analyzer: AnalyzerEngine | None = None  # type: ignore[name-defined]  # noqa: F821
_anonymizer: AnonymizerEngine | None = None  # type: ignore[name-defined]  # noqa: F821
_ocr_reader: Any = None
_ocr_available: bool = False
_service_ready: bool = False


@dataclass
class ScanAndMaskResult:
    masked_text: str
    original_text: str
    entities_detected: list[dict] = field(default_factory=list)
    entities_masked: list[str] = field(default_factory=list)
    pii_count: int = 0


@dataclass
class DocumentMaskResult:
    masked_text: str
    entities_detected: list[dict] = field(default_factory=list)
    entities_masked: list[str] = field(default_factory=list)
    pii_count: int = 0
    ocr_performed: bool = False
    ocr_failed: bool = False


def init_pii_service(ocr_engine: str = "easyocr") -> None:
    """Initialise all PII service components at app startup.

    Must be called once from the FastAPI lifespan startup event. Failures are logged
    but do not raise — the service degrades gracefully per BR-PII-02.
    """
    global _analyzer, _anonymizer, _ocr_reader, _ocr_available, _service_ready

    # ── Presidio engines ──────────────────────────────────────────────────────
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        from presidio_anonymizer import AnonymizerEngine

        from app.services.pii_indian_recognizers import ALL_INDIAN_RECOGNIZERS

        # Build NLP engine with en_core_web_lg (spaCy)
        provider = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_lg"}],
        })
        nlp_engine = provider.create_engine()

        # Register Indian recognizers
        registry = AnalyzerEngine(nlp_engine=nlp_engine).registry
        for RecognizerClass in ALL_INDIAN_RECOGNIZERS:
            registry.add_recognizer(RecognizerClass())

        _analyzer = AnalyzerEngine(nlp_engine=nlp_engine, registry=registry)
        _anonymizer = AnonymizerEngine()
        logger.info("PII service: Presidio engines initialised")
    except Exception as exc:
        logger.error("PII service: failed to initialise Presidio: %s", exc)
        _service_ready = False
        return  # Cannot proceed without Presidio

    # ── OCR engine ────────────────────────────────────────────────────────────
    try:
        if ocr_engine == "easyocr":
            import easyocr
            _ocr_reader = easyocr.Reader(["en", "hi"], gpu=False)
            _ocr_available = True
            logger.info("PII service: EasyOCR reader initialised (en + hi)")
        elif ocr_engine == "tesseract":
            import pytesseract  # noqa: F401 — just verify it's importable
            _ocr_reader = "tesseract"
            _ocr_available = True
            logger.info("PII service: Tesseract OCR configured")
        else:
            logger.warning("PII service: unknown OCR engine '%s', OCR disabled", ocr_engine)
    except Exception as exc:
        logger.warning(
            "PII service: OCR init failed (%s), document masking degraded: %s",
            ocr_engine, exc,
        )
        _ocr_available = False

    _service_ready = True
    logger.info(
        "PII service ready (ocr_available=%s, ocr_engine=%s)",
        _ocr_available, ocr_engine,
    )


def is_ready() -> bool:
    return _service_ready


def is_ocr_available() -> bool:
    return _ocr_available


# ──────────────────────────────────────────────────── Core masking functions


def scan_and_mask(
    text: str,
    effective_rules: dict[str, dict],
    workspace_id: int,
    language: str = "en",
) -> ScanAndMaskResult:
    """Detect and mask PII in a text string.

    Returns the original text unchanged on any error (BR-PII-02).
    """
    if not _service_ready or _analyzer is None or _anonymizer is None:
        return ScanAndMaskResult(masked_text=text, original_text=text)

    if not text or not text.strip():
        return ScanAndMaskResult(masked_text=text, original_text=text)

    try:
        from presidio_anonymizer.entities import OperatorConfig

        # Step 1: Analyse
        results = _analyzer.analyze(text=text, language=language)

        # Step 2: Filter by confidence threshold and "ignore" action
        filtered = []
        for result in results:
            rule = _get_rule(effective_rules, result.entity_type)
            if rule.get("action") == "ignore":
                continue
            threshold = rule.get("confidence_threshold", 0.5)
            if result.score < threshold:
                continue
            filtered.append(result)

        if not filtered:
            return ScanAndMaskResult(masked_text=text, original_text=text)

        # Step 3: Build operator config per entity type
        operators: dict[str, OperatorConfig] = {}
        for result in filtered:
            entity_type = result.entity_type
            if entity_type in operators:
                continue
            rule = _get_rule(effective_rules, entity_type)
            action = rule.get("action", "detect_only")
            strategy = rule.get("strategy", "redact")

            if action == "detect_only":
                # No anonymization — but still record detection
                operators[entity_type] = OperatorConfig("keep")
            elif action in ("redact", "hash", "partial_mask"):
                operators[entity_type] = _build_operator(entity_type, strategy)
            else:
                operators[entity_type] = OperatorConfig("keep")

        # Step 4: Anonymize
        anonymized = _anonymizer.anonymize(
            text=text,
            analyzer_results=filtered,
            operators=operators,
        )

        # Step 5: Collect detection metadata for audit
        entities_detected = [
            {
                "entity_type": r.entity_type,
                "score": r.score,
                "start": r.start,
                "end": r.end,
            }
            for r in filtered
        ]
        entities_masked = list({r.entity_type for r in filtered})

        return ScanAndMaskResult(
            masked_text=anonymized.text,
            original_text=text,
            entities_detected=entities_detected,
            entities_masked=entities_masked,
            pii_count=len(filtered),
        )

    except Exception as exc:
        logger.warning("scan_and_mask failed (workspace=%s): %s", workspace_id, exc)
        return ScanAndMaskResult(masked_text=text, original_text=text)


def extract_and_mask_document(
    base64_image: str,
    effective_rules: dict[str, dict],
    workspace_id: int,
) -> DocumentMaskResult:
    """Extract text from a base64-encoded image and mask PII.

    On OCR failure returns a placeholder text (never the raw image).
    Returns the placeholder on any error (BR-PII-02, BR-PII-04).
    """
    if not _ocr_available or _ocr_reader is None:
        return DocumentMaskResult(
            masked_text="[Document: OCR not available. Text extraction disabled.]",
            ocr_failed=True,
        )

    try:
        image_bytes = base64.b64decode(base64_image)
    except Exception:
        return DocumentMaskResult(
            masked_text="[Document: Invalid base64 image data.]",
            ocr_failed=True,
        )

    try:
        extracted_text = _run_ocr(image_bytes)
    except Exception as exc:
        logger.warning("OCR extraction failed (workspace=%s): %s", workspace_id, exc)
        return DocumentMaskResult(
            masked_text="[Document: OCR extraction failed. No text content available.]",
            ocr_failed=True,
            ocr_performed=True,
        )

    if not extracted_text.strip():
        return DocumentMaskResult(
            masked_text="[Document: No text detected in image.]",
            ocr_performed=True,
        )

    scan_result = scan_and_mask(extracted_text, effective_rules, workspace_id)

    return DocumentMaskResult(
        masked_text=scan_result.masked_text,
        entities_detected=scan_result.entities_detected,
        entities_masked=scan_result.entities_masked,
        pii_count=scan_result.pii_count,
        ocr_performed=True,
    )


# ──────────────────────────────────────────────────── Helpers


def _run_ocr(image_bytes: bytes) -> str:
    """Run OCR on raw image bytes using the configured engine."""
    import io

    from PIL import Image

    image = Image.open(io.BytesIO(image_bytes))

    if _ocr_reader == "tesseract":
        import pytesseract
        return pytesseract.image_to_string(image)
    else:
        # EasyOCR expects a numpy array or file path
        import numpy as np
        img_array = np.array(image)
        results = _ocr_reader.readtext(img_array, detail=0)
        return " ".join(results)


def _get_rule(effective_rules: dict, entity_type: str) -> dict:
    return effective_rules.get(entity_type, {
        "action": "detect_only",
        "strategy": "redact",
        "confidence_threshold": 0.5,
    })


def _build_operator(entity_type: str, strategy: str) -> OperatorConfig:  # type: ignore[name-defined]  # noqa: F821
    from presidio_anonymizer.entities import OperatorConfig

    if strategy == "hash":
        return OperatorConfig(
            "custom",
            {"lambda": lambda text: f"{entity_type}_" + hashlib.sha256(text.encode()).hexdigest()[:12]},
        )
    elif strategy == "partial_mask":
        return OperatorConfig("mask", {"masking_char": "*", "chars_to_mask": -4, "from_end": True})
    else:
        # Default: redact
        return OperatorConfig("replace", {"new_value": f"[{entity_type}_REDACTED]"})
