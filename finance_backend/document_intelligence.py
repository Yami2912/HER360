from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import re
from typing import Any


@dataclass
class ExtractedFieldPayload:
    field_name: str
    raw_value: str | None
    normalized_value: Any = None
    confidence: float = 0.0
    page_number: int | None = 1
    bbox: list[float] | None = None
    valid_from: date | None = None
    expires_on: date | None = None


@dataclass
class ExtractionOutput:
    backend_name: str
    doc_type_predicted: str
    doc_type_confidence: float
    fields: list[ExtractedFieldPayload] = field(default_factory=list)
    extra_flags: list[dict[str, Any]] = field(default_factory=list)


class DocumentExtractor(ABC):
    name: str = "base"

    @abstractmethod
    def extract(self, file_path: str, mime_type: str) -> ExtractionOutput:
        raise NotImplementedError


class StubPlaceholderExtractor(DocumentExtractor):
    """Starter extractor for wiring and testing routes before plugging in OCR/VLM models."""

    name = "stub_v1"

    def extract(self, file_path: str, mime_type: str) -> ExtractionOutput:
        return ExtractionOutput(
            backend_name=self.name,
            doc_type_predicted="unclassified_document",
            doc_type_confidence=0.25,
            fields=[],
            extra_flags=[
                {
                    "flag_type": "low_confidence",
                    "severity": "medium",
                    "message": "Document type and fields require manual or model-backed verification.",
                    "details": {"file_path": file_path, "mime_type": mime_type},
                }
            ],
        )


class TextOcrRuleExtractor(DocumentExtractor):
    """
    Baseline extractor: reads text from text-based files or runs optional
    Pillow/pytesseract OCR on images, then extracts basic document type, IDs,
    and dates using deterministic rules.
    """

    name = "text_ocr_rules_v1"

    DOC_KEYWORDS = {
        "pan_card": ["permanent account number", "income tax department", "pan"],
        "income_certificate": ["income certificate", "annual income", "tehsildar", "revenue"],
        "category_certificate": [
            "caste certificate",
            "backward class",
            "non-creamy layer",
            "obc",
            "sc",
            "st",
            "ews",
        ],
        "business_registration": [
            "udyam",
            "msme",
            "gst",
            "certificate of registration",
            "enterprise",
        ],
        "bank_document": ["bank", "account no", "ifsc", "passbook", "statement"],
    }

    DATE_PATTERN = re.compile(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b")
    PAN_PATTERN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")

    def _read_raw_text(self, file_path: str, mime_type: str) -> tuple[str, list[dict[str, Any]]]:
        path = Path(file_path)
        flags: list[dict[str, Any]] = []

        if path.suffix.lower() in {".txt", ".md", ".csv", ".json"}:
            return path.read_text(encoding="utf-8", errors="replace"), flags

        if mime_type.startswith("image/") or path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            try:
                from PIL import Image
                import pytesseract

                with Image.open(path) as img:
                    text = pytesseract.image_to_string(img) or ""
                if not text.strip():
                    flags.append(
                        {
                            "flag_type": "missing_key_field",
                            "severity": "medium",
                            "message": "OCR produced no readable text from the uploaded image.",
                            "details": {"file_path": str(path)},
                        }
                    )
                return text, flags
            except ImportError:
                flags.append(
                    {
                        "flag_type": "low_confidence",
                        "severity": "medium",
                        "message": "Optional OCR dependencies (Pillow/pytesseract) are not installed; text extraction skipped.",
                        "details": {"file_path": str(path)},
                    }
                )
                return "", flags
            except Exception as exc:
                flags.append(
                    {
                        "flag_type": "low_confidence",
                        "severity": "medium",
                        "message": f"OCR extraction encountered an error: {exc}",
                        "details": {"file_path": str(path)},
                    }
                )
                return "", flags

        return "", flags

    def extract(self, file_path: str, mime_type: str) -> ExtractionOutput:
        text, extra_flags = self._read_raw_text(file_path, mime_type)
        lower = text.lower()

        best_type = "unclassified_document"
        best_hits = 0
        for doc_type, keywords in self.DOC_KEYWORDS.items():
            hits = sum(1 for kw in keywords if kw in lower)
            if hits > best_hits:
                best_hits = hits
                best_type = doc_type

        doc_conf = min(0.9, 0.55 + 0.12 * best_hits) if best_hits > 0 else 0.30
        fields: list[ExtractedFieldPayload] = []

        pan_match = self.PAN_PATTERN.search(text.upper())
        if pan_match:
            fields.append(
                ExtractedFieldPayload(
                    field_name="pan_number",
                    raw_value=pan_match.group(0),
                    normalized_value={"pan": pan_match.group(0)},
                    confidence=0.85,
                    page_number=1,
                )
            )

        dates = self.DATE_PATTERN.findall(text)
        if dates:
            fields.append(
                ExtractedFieldPayload(
                    field_name="detected_dates",
                    raw_value=", ".join(dates),
                    normalized_value={"dates": dates},
                    confidence=0.70,
                    page_number=1,
                )
            )

        return ExtractionOutput(
            backend_name=self.name,
            doc_type_predicted=best_type,
            doc_type_confidence=doc_conf,
            fields=fields,
            extra_flags=extra_flags,
        )


def check_profile_field_consistency(
    profile_name: str | None,
    extracted_fields: list[ExtractedFieldPayload],
) -> list[dict[str, Any]]:
    """
    Compares any extracted applicant_name field against WomanProfile.profile_name.
    Flags mismatches for review rather than auto-approving.
    """
    if not profile_name:
        return []

    norm_profile = " ".join(profile_name.lower().split())
    flags: list[dict[str, Any]] = []

    for item in extracted_fields:
        if item.field_name == "applicant_name" and item.raw_value:
            norm_doc = " ".join(item.raw_value.lower().split())
            if norm_profile and norm_doc and norm_profile != norm_doc:
                flags.append(
                    {
                        "flag_type": "profile_mismatch",
                        "severity": "high",
                        "message": f"Extracted name '{item.raw_value}' does not match profile name '{profile_name}'.",
                        "details": {
                            "extracted_name": item.raw_value,
                            "profile_name": profile_name,
                        },
                    }
                )
    return flags


def evaluate_extraction_uncertainty(
    output: ExtractionOutput,
    confidence_threshold: float = 0.75,
    today: date | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Returns (processing_status, flags).
    Ensures uncertain or expired extractions route to 'needs_review' rather than 'processed'.
    """
    today = today or date.today()
    flags: list[dict[str, Any]] = list(output.extra_flags)

    if output.doc_type_confidence < confidence_threshold:
        flags.append(
            {
                "flag_type": "low_confidence",
                "severity": "medium",
                "message": f"Document classification confidence ({output.doc_type_confidence:.2f}) is below threshold ({confidence_threshold:.2f}).",
                "details": {"doc_type": output.doc_type_predicted, "confidence": output.doc_type_confidence},
            }
        )

    for item in output.fields:
        if item.confidence < confidence_threshold:
            flags.append(
                {
                    "flag_type": "low_confidence",
                    "severity": "medium",
                    "message": f"Field '{item.field_name}' has low extraction confidence ({item.confidence:.2f}).",
                    "details": {"field_name": item.field_name, "confidence": item.confidence, "page": item.page_number},
                }
            )
        if item.expires_on is not None and item.expires_on < today:
            flags.append(
                {
                    "flag_type": "expired_document",
                    "severity": "high",
                    "message": f"Extracted validity/expiry date ({item.expires_on.isoformat()}) for '{item.field_name}' has passed.",
                    "details": {"field_name": item.field_name, "expires_on": item.expires_on.isoformat()},
                }
            )

    status = "needs_review" if flags else "processed"
    return status, flags