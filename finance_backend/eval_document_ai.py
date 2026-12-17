from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import re
import tempfile
import time

from document_intelligence import (
    DocumentExtractor,
    ExtractedFieldPayload,
    ExtractionOutput,
    TextOcrRuleExtractor,
    evaluate_extraction_uncertainty,
)


class StructuredLayoutRuleExtractor(DocumentExtractor):
    """
    Second candidate extractor for comparison: parses labeled key-value lines,
    dates (including validity/expiry cues), and document types with explicit
    confidence calibration.
    """

    name = "structured_layout_rules_v2"

    DOC_PATTERNS = {
        "pan_card": [r"\bpan\b", r"permanent account number", r"income tax"],
        "income_certificate": [r"income certificate", r"annual income", r"tehsildar", r"income\s*:"],
        "category_certificate": [
            r"category certificate",
            r"caste certificate",
            r"\bobc\b",
            r"\bsc\b",
            r"\bst\b",
            r"\bews\b",
            r"non-creamy layer",
        ],
        "business_registration": [r"\budyam\b", r"\bmsme\b", r"\bgst\b", r"enterprise", r"registration"],
        "bank_document": [r"\bbank\b", r"\bifsc\b", r"account\s*(no|number)", r"passbook"],
    }

    PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
    IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
    ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
    EXPIRY_LINE_RE = re.compile(
        r"(valid\s*(?:up\s*to|till)|expir(?:y|es)\s*(?:on|date)?)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})",
        re.I,
    )
    NAME_LINE_RE = re.compile(r"^(?:applicant\s*name|name)\s*[:\-]\s*(.+)$", re.I | re.M)

    def _read_text(self, file_path: str, mime_type: str) -> str:
        path = Path(file_path)
        if path.suffix.lower() in {".txt", ".md", ".csv", ".json"}:
            return path.read_text(encoding="utf-8", errors="replace")
        if mime_type.startswith("image/") or path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            try:
                from PIL import Image
                import pytesseract

                with Image.open(path) as img:
                    return pytesseract.image_to_string(img) or ""
            except Exception:
                return ""
        return ""

    def extract(self, file_path: str, mime_type: str) -> ExtractionOutput:
        text = self._read_text(file_path, mime_type)
        lower = text.lower()
        flags = []

        if not text.strip():
            flags.append(
                {
                    "flag_type": "missing_key_field",
                    "severity": "medium",
                    "message": "No readable text extracted for structured layout parsing.",
                    "details": {"file_path": file_path},
                }
            )
            return ExtractionOutput(
                backend_name=self.name,
                doc_type_predicted="unclassified_document",
                doc_type_confidence=0.20,
                fields=[],
                extra_flags=flags,
            )

        best_type = "unclassified_document"
        best_score = 0
        for doc_type, patterns in self.DOC_PATTERNS.items():
            score = sum(1 for pat in patterns if re.search(pat, lower))
            if score > best_score:
                best_score = score
                best_type = doc_type

        doc_conf = min(0.95, 0.65 + 0.12 * best_score) if best_score > 0 else 0.30
        fields: list[ExtractedFieldPayload] = []

        name_match = self.NAME_LINE_RE.search(text)
        if name_match:
            fields.append(
                ExtractedFieldPayload(
                    field_name="applicant_name",
                    raw_value=name_match.group(1).strip(),
                    normalized_value={"name": name_match.group(1).strip()},
                    confidence=0.88,
                    page_number=1,
                )
            )

        pan_match = self.PAN_RE.search(text.upper())
        if pan_match:
            fields.append(
                ExtractedFieldPayload(
                    field_name="pan_number",
                    raw_value=pan_match.group(0),
                    normalized_value={"pan": pan_match.group(0)},
                    confidence=0.92,
                    page_number=1,
                )
            )

        ifsc_match = self.IFSC_RE.search(text.upper())
        if ifsc_match:
            fields.append(
                ExtractedFieldPayload(
                    field_name="ifsc_code",
                    raw_value=ifsc_match.group(0),
                    normalized_value={"ifsc": ifsc_match.group(0)},
                    confidence=0.86,
                    page_number=1,
                )
            )

        expiry_match = self.EXPIRY_LINE_RE.search(text)
        if expiry_match:
            exp_str = expiry_match.group(2)
            try:
                exp_date = date.fromisoformat(exp_str)
            except ValueError:
                exp_date = None
            fields.append(
                ExtractedFieldPayload(
                    field_name="certificate_validity",
                    raw_value=exp_str,
                    normalized_value={"valid_until": exp_str},
                    confidence=0.85,
                    page_number=1,
                    expires_on=exp_date,
                )
            )
        else:
            dates = self.ISO_DATE_RE.findall(text)
            if dates:
                fields.append(
                    ExtractedFieldPayload(
                        field_name="issue_or_reference_date",
                        raw_value=dates[0],
                        normalized_value={"date": dates[0]},
                        confidence=0.78,
                        page_number=1,
                    )
                )

        return ExtractionOutput(
            backend_name=self.name,
            doc_type_predicted=best_type,
            doc_type_confidence=doc_conf,
            fields=fields,
            extra_flags=flags,
        )


def _normalize_name(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9\s]+", " ", (name or "").lower()).split())


def evaluate_with_profile_check(
    output: ExtractionOutput,
    expected_holder_name: str | None = None,
) -> tuple[str, list[dict]]:
    status, flags = evaluate_extraction_uncertainty(output)
    merged_flags = list(flags or [])

    if expected_holder_name:
        expected_norm = _normalize_name(expected_holder_name)
        for f in output.fields or []:
            if f.field_name == "applicant_name":
                extracted_val = (
                    (f.normalized_value or {}).get("name")
                    if isinstance(f.normalized_value, dict)
                    else f.raw_value
                )
                extracted_norm = _normalize_name(str(extracted_val or ""))
                if extracted_norm and expected_norm and extracted_norm != expected_norm:
                    merged_flags.append(
                        {
                            "flag_type": "cross_document_mismatch",
                            "severity": "high",
                            "message": (
                                f"Extracted name '{extracted_val}' does not match "
                                f"expected holder '{expected_holder_name}'."
                            ),
                            "details": {
                                "extracted_name": extracted_val,
                                "expected_name": expected_holder_name,
                            },
                        }
                    )
                    status = "needs_review"

    return status, merged_flags


def _make_synthetic_png_bytes(lines: list[str]) -> bytes | None:
    try:
        from io import BytesIO
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (640, 220), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        y = 20
        for line in lines:
            draw.text((24, y), line, fill=(20, 20, 20))
            y += 32
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


@dataclass
class EvalCase:
    case_id: str
    filename: str
    mime_type: str
    content: bytes
    expected_doc_type: str
    expected_status: str  # "processed" | "needs_review"
    expected_holder_name: str | None = None



def _build_synthetic_png_bytes() -> bytes | None:
    try:
        from io import BytesIO
        from PIL import Image, ImageDraw
    except ImportError:
        return None

    img = Image.new("RGB", (640, 220), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    lines = [
        "Income Tax Department",
        "Permanent Account Number (PAN)",
        "Name: Palak Patil",
        "PAN: ABCDE1234F",
    ]
    y = 24
    for line in lines:
        draw.text((24, y), line, fill=(15, 15, 15))
        y += 36

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def build_sample_corpus() -> list[EvalCase]:
    today = date.today()
    valid_until = (today + timedelta(days=180)).isoformat()
    expired_until = (today - timedelta(days=20)).isoformat()

    cases = [
        EvalCase(
            case_id="pan_valid",
            filename="pan_sample.txt",
            mime_type="text/plain",
            content=(
                f"Income Tax Department\nPermanent Account Number (PAN)\n"
                f"Name: Palak Patil\nPAN: ABCDE1234F\nDate: {today.isoformat()}\n"
            ).encode("utf-8"),
            expected_doc_type="pan_card",
            expected_status="processed",
            expected_holder_name="Palak Patil",
        ),
        EvalCase(
            case_id="income_expired",
            filename="income_expired.txt",
            mime_type="text/plain",
            content=(
                f"Revenue / Tehsildar Office\nIncome Certificate\nName: Palak Patil\n"
                f"Annual Income: 180000\nValid up to: {expired_until}\n"
            ).encode("utf-8"),
            expected_doc_type="income_certificate",
            expected_status="needs_review",
            expected_holder_name="Palak Patil",
        ),
        EvalCase(
            case_id="category_valid",
            filename="category_valid.txt",
            mime_type="text/plain",
            content=(
                f"Backward Class / OBC Certificate\nName: Palak Patil\n"
                f"Valid till: {valid_until}\n"
            ).encode("utf-8"),
            expected_doc_type="category_certificate",
            expected_status="processed",
            expected_holder_name="Palak Patil",
        ),
        EvalCase(
            case_id="name_mismatch_pan",
            filename="pan_mismatch.txt",
            mime_type="text/plain",
            content=(
                f"Income Tax Department\nPermanent Account Number (PAN)\n"
                f"Name: Ananya Deshmukh\nPAN: FGHIJ5678K\nDate: {today.isoformat()}\n"
            ).encode("utf-8"),
            expected_doc_type="pan_card",
            expected_status="needs_review",
            expected_holder_name="Palak Patil",
        ),
        EvalCase(
            case_id="ambiguous_blank",
            filename="blank_scan.txt",
            mime_type="text/plain",
            content=b"   \n  ",
            expected_doc_type="unclassified_document",
            expected_status="needs_review",
            expected_holder_name="Palak Patil",
        ),
    ]

    png_bytes = _make_synthetic_png_bytes(
        [
            "Income Tax Department",
            "Permanent Account Number (PAN)",
            "Name: Palak Patil",
            "PAN: ABCDE1234F",
        ]
    )
    if png_bytes:
        cases.append(
            EvalCase(
                case_id="synthetic_png_scan",
                filename="pan_scan.png",
                mime_type="image/png",
                content=png_bytes,
                expected_doc_type="pan_card",
                expected_status="processed",
                expected_holder_name="Palak Patil",
            )
        )


    png_bytes = _build_synthetic_png_bytes()
    if png_bytes is not None:
        cases.append(
            EvalCase(
                case_id="synthetic_png_ocr",
                filename="pan_scan.png",
                mime_type="image/png",
                content=png_bytes,
                expected_doc_type="pan_card",
                expected_status="processed",
                expected_holder_name="Palak Patil",
            )
        )

    return cases


def run_benchmark() -> None:
    extractors: list[DocumentExtractor] = [
        TextOcrRuleExtractor(),
        StructuredLayoutRuleExtractor(),
    ]
    cases = build_sample_corpus()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        case_files = []
        for c in cases:
            fpath = tmp_path / c.filename
            fpath.write_bytes(c.content)
            case_files.append((c, str(fpath)))

        print("\n=== Document AI Extractor Benchmark ===")
        for ext in extractors:
            doc_type_correct = 0
            status_correct = 0
            total_fields = 0
            start = time.perf_counter()

            for c, fpath in case_files:
                out = ext.extract(fpath, c.mime_type)
                status, _ = evaluate_with_profile_check(out, c.expected_holder_name)
                if out.doc_type_predicted == c.expected_doc_type:
                    doc_type_correct += 1
                if status == c.expected_status:
                    status_correct += 1
                total_fields += len(out.fields)

            elapsed_ms = (time.perf_counter() - start) * 1000.0
            n = len(cases)
            print(
                f"- {ext.name:28s} | "
                f"doc_type_acc: {doc_type_correct}/{n} ({100.0 * doc_type_correct / n:.1f}%) | "
                f"uncertainty_routing_acc: {status_correct}/{n} ({100.0 * status_correct / n:.1f}%) | "
                f"fields_extracted: {total_fields} | "
                f"time: {elapsed_ms:.2f} ms"
            )


if __name__ == "__main__":
    run_benchmark()