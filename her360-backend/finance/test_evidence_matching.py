from datetime import date, timedelta

from evidence_matcher import evaluate_requirement_against_documents
from models_documents import DocumentReviewFlag, ExtractedEvidenceField, UploadedDocument
from models_evidence_matching import SchemeRequirement


def _make_doc(doc_id, profile_id, filename, doc_type, status="processed", fields=None, flags=None):
    doc = UploadedDocument(
        id=doc_id,
        profile_id=profile_id,
        original_filename=filename,
        storage_path=f"/tmp/{filename}",
        mime_type="application/pdf",
        sha256_hash="0" * 64,
        doc_type_predicted=doc_type,
        doc_type_confidence=0.95,
        extractor_backend="test",
        processing_status=status,
    )
    doc.fields = fields or []
    doc.flags = flags or []
    return doc


def test_missing_when_no_matching_document():
    req = SchemeRequirement(
        id=1,
        opportunity_id=3,
        requirement_code="REQ_CAT_CERT",
        requirement_type="category",
        description="Backward class certificate required",
        mandatory=True,
        accepted_doc_types=["category_certificate"],
        validation_spec={},
        confidence_status="confirmed",
    )
    res = evaluate_requirement_against_documents(req, [])
    assert res.match_status == "missing"
    assert res.document_id is None


def test_expired_when_field_past_expiry():
    req = SchemeRequirement(
        id=2,
        opportunity_id=3,
        requirement_code="REQ_INCOME",
        requirement_type="income",
        description="Valid income certificate",
        mandatory=True,
        accepted_doc_types=["income_certificate"],
        validation_spec={},
        confidence_status="confirmed",
    )
    expired_field = ExtractedEvidenceField(
        field_name="annual_income",
        raw_value="220000",
        confidence=0.95,
        expires_on=date.today() - timedelta(days=10),
    )
    doc = _make_doc(10, 99, "income.pdf", "income_certificate", fields=[expired_field])
    res = evaluate_requirement_against_documents(req, [doc])
    assert res.match_status == "expired"
    assert res.document_id == 10


def test_inconsistent_when_two_docs_conflict_on_required_field():
    req = SchemeRequirement(
        id=3,
        opportunity_id=10,
        requirement_code="REQ_PAN",
        requirement_type="identity",
        description="PAN verification",
        mandatory=True,
        accepted_doc_types=["pan_card"],
        validation_spec={"required_fields": ["pan_number"]},
        confidence_status="confirmed",
    )
    doc1 = _make_doc(
        11,
        99,
        "pan_a.pdf",
        "pan_card",
        fields=[ExtractedEvidenceField(field_name="pan_number", raw_value="ABCDE1234F", confidence=0.95)],
    )
    doc2 = _make_doc(
        12,
        99,
        "pan_b.pdf",
        "pan_card",
        fields=[ExtractedEvidenceField(field_name="pan_number", raw_value="XYZDE9999K", confidence=0.95)],
    )
    res = evaluate_requirement_against_documents(req, [doc1, doc2])
    assert res.match_status == "inconsistent"


def test_needs_review_when_document_has_unresolved_flag():
    req = SchemeRequirement(
        id=4,
        opportunity_id=3,
        requirement_code="REQ_PAN",
        requirement_type="identity",
        description="PAN verification",
        mandatory=True,
        accepted_doc_types=["pan_card"],
        validation_spec={"required_fields": ["pan_number"]},
        confidence_status="confirmed",
    )
    flag = DocumentReviewFlag(
        flag_type="low_confidence",
        severity="medium",
        message="Blurry scan",
        resolved=False,
    )
    doc = _make_doc(
        13,
        99,
        "pan_blurry.png",
        "pan_card",
        status="needs_review",
        fields=[ExtractedEvidenceField(field_name="pan_number", raw_value="ABCDE1234F", confidence=0.60)],
        flags=[flag],
    )
    res = evaluate_requirement_against_documents(req, [doc])
    assert res.match_status == "needs_review"


def test_supported_when_valid_and_verified_fields_present():
    req = SchemeRequirement(
        id=5,
        opportunity_id=3,
        requirement_code="REQ_PAN",
        requirement_type="identity",
        description="PAN verification",
        mandatory=True,
        accepted_doc_types=["pan_card"],
        validation_spec={"required_fields": ["pan_number"]},
        confidence_status="confirmed",
    )
    doc = _make_doc(
        14,
        99,
        "pan_clear.png",
        "pan_card",
        status="processed",
        fields=[
            ExtractedEvidenceField(
                field_name="pan_number",
                raw_value="ABCDE1234F",
                confidence=0.96,
                expires_on=date.today() + timedelta(days=365),
            )
        ],
    )
    res = evaluate_requirement_against_documents(req, [doc])
    assert res.match_status == "supported"
    assert res.document_id == 14