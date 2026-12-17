from dataclasses import dataclass
from datetime import date
from typing import Any

from models_documents import ExtractedEvidenceField, UploadedDocument
from models_evidence_matching import SchemeRequirement


@dataclass
class MatchEvaluationResult:
    requirement_id: int
    requirement_code: str
    opportunity_id: int
    document_id: int | None
    match_status: str  # supported | missing | expired | inconsistent | needs_review
    reason: str
    details: dict[str, Any]


def _normalize_val(val: Any) -> str:
    if val is None:
        return ""
    return " ".join(str(val).strip().lower().split())


def _find_cross_doc_conflicts(
    docs_with_fields: list[tuple[UploadedDocument, list[ExtractedEvidenceField]]],
    field_name: str,
) -> list[dict[str, Any]]:
    """Checks whether multiple documents for the same profile disagree on a given field."""
    observed: dict[str, list[tuple[int, str]]] = {}
    for doc, fields in docs_with_fields:
        for f in fields:
            if f.field_name == field_name and f.raw_value:
                norm = _normalize_val(f.raw_value)
                if norm:
                    observed.setdefault(norm, []).append((doc.id, f.raw_value))

    if len(observed) > 1:
        return [
            {
                "field_name": field_name,
                "conflicting_values": [
                    {"document_id": doc_id, "raw_value": raw_val}
                    for norm_vals in observed.values()
                    for doc_id, raw_val in norm_vals
                ],
            }
        ]
    return []


def evaluate_requirement_against_documents(
    requirement: SchemeRequirement,
    documents: list[UploadedDocument],
    confidence_threshold: float = 0.75,
    today: date | None = None,
) -> MatchEvaluationResult:
    today = today or date.today()
    accepted_types = set((requirement.accepted_doc_types or []) + (requirement.alternative_doc_types or []))
    spec = requirement.validation_spec or {}
    required_fields = list(spec.get("required_fields") or [])

    docs_with_fields: list[tuple[UploadedDocument, list[ExtractedEvidenceField]]] = [
        (doc, list(doc.fields or [])) for doc in documents
    ]

    # 1. Check cross-document conflicts on required fields first
    conflicts: list[dict[str, Any]] = []
    for req_field in required_fields:
        conflicts.extend(_find_cross_doc_conflicts(docs_with_fields, req_field))

    if conflicts:
        first_doc_id = conflicts[0]["conflicting_values"][0]["document_id"]
        return MatchEvaluationResult(
            requirement_id=requirement.id,
            requirement_code=requirement.requirement_code,
            opportunity_id=requirement.opportunity_id,
            document_id=first_doc_id,
            match_status="inconsistent",
            reason=f"Conflicting values detected across uploaded documents for requirement '{requirement.requirement_code}'.",
            details={"conflicts": conflicts, "source_reference": requirement.source_reference},
        )

    # 2. Filter candidate documents matching accepted or alternative document types
    matching_docs = [
        (doc, fields)
        for doc, fields in docs_with_fields
        if not accepted_types or (doc.doc_type_predicted in accepted_types)
    ]

    if not matching_docs:
        return MatchEvaluationResult(
            requirement_id=requirement.id,
            requirement_code=requirement.requirement_code,
            opportunity_id=requirement.opportunity_id,
            document_id=None,
            match_status="missing",
            reason=f"No uploaded document matches accepted types {sorted(accepted_types) or ['any']}.",
            details={
                "accepted_doc_types": sorted(accepted_types),
                "source_reference": requirement.source_reference,
            },
        )

    # Inspect the most recently uploaded matching document
    doc, fields = sorted(matching_docs, key=lambda pair: pair[0].id, reverse=True)[0]
    field_map = {f.field_name: f for f in fields if f.field_name}

    # 3. Check expiry dates on extracted fields
    expired_fields = [
        f.field_name for f in fields if f.expires_on is not None and f.expires_on < today
    ]
    if expired_fields:
        return MatchEvaluationResult(
            requirement_id=requirement.id,
            requirement_code=requirement.requirement_code,
            opportunity_id=requirement.opportunity_id,
            document_id=doc.id,
            match_status="expired",
            reason=f"Document '{doc.original_filename}' has expired field(s): {', '.join(expired_fields)}.",
            details={
                "expired_fields": expired_fields,
                "source_reference": requirement.source_reference,
            },
        )

    # 4. Check for unresolved document flags or low confidence / missing required fields
    unresolved_flags = [fl.flag_type for fl in (doc.flags or []) if not fl.resolved]
    missing_req_fields = [fn for fn in required_fields if fn not in field_map or not field_map[fn].raw_value]
    low_conf_fields = [
        f.field_name for f in fields if f.confidence < confidence_threshold
    ]

    if requirement.confidence_status != "confirmed":
        return MatchEvaluationResult(
            requirement_id=requirement.id,
            requirement_code=requirement.requirement_code,
            opportunity_id=requirement.opportunity_id,
            document_id=doc.id,
            match_status="needs_review",
            reason=f"Official requirement rule status is '{requirement.confidence_status}'; manual verification required.",
            details={
                "requirement_confidence_status": requirement.confidence_status,
                "source_reference": requirement.source_reference,
            },
        )

    if doc.processing_status == "needs_review" or unresolved_flags or missing_req_fields or low_conf_fields:
        return MatchEvaluationResult(
            requirement_id=requirement.id,
            requirement_code=requirement.requirement_code,
            opportunity_id=requirement.opportunity_id,
            document_id=doc.id,
            match_status="needs_review",
            reason="Evidence requires review due to pending document flags, low extraction confidence, or missing fields.",
            details={
                "unresolved_flags": unresolved_flags,
                "missing_required_fields": missing_req_fields,
                "low_confidence_fields": low_conf_fields,
                "source_reference": requirement.source_reference,
            },
        )

    return MatchEvaluationResult(
        requirement_id=requirement.id,
        requirement_code=requirement.requirement_code,
        opportunity_id=requirement.opportunity_id,
        document_id=doc.id,
        match_status="supported",
        reason=f"Requirement satisfied by '{doc.original_filename}' ({doc.doc_type_predicted}).",
        details={
            "matched_fields": sorted(field_map.keys()),
            "source_reference": requirement.source_reference,
        },
    )


def match_profile_requirements(
    profile_id: int,
    requirements: list[SchemeRequirement],
    documents: list[UploadedDocument],
    confidence_threshold: float = 0.75,
    today: date | None = None,
) -> list[MatchEvaluationResult]:
    return [
        evaluate_requirement_against_documents(
            req,
            documents,
            confidence_threshold=confidence_threshold,
            today=today,
        )
        for req in requirements
    ]