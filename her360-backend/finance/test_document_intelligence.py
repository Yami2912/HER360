import io
from datetime import date, timedelta
from app import create_app
from document_intelligence import (
    DocumentExtractor,
    ExtractedFieldPayload,
    ExtractionOutput,
    check_profile_field_consistency,
)
from extensions import db
from models_documents import DocumentReviewFlag, ExtractedEvidenceField, UploadedDocument


class FakeHighConfidenceExtractor(DocumentExtractor):
    name = "fake_high_conf"

    def extract(self, file_path: str, mime_type: str) -> ExtractionOutput:
        return ExtractionOutput(
            backend_name=self.name,
            doc_type_predicted="income_certificate",
            doc_type_confidence=0.95,
            fields=[
                ExtractedFieldPayload(
                    field_name="applicant_name",
                    raw_value="Test Applicant",
                    normalized_value={"name": "Test Applicant"},
                    confidence=0.92,
                    page_number=1,
                    expires_on=date.today() + timedelta(days=180),
                )
            ],
        )


class FakeExpiredExtractor(DocumentExtractor):
    name = "fake_expired"

    def extract(self, file_path: str, mime_type: str) -> ExtractionOutput:
        return ExtractionOutput(
            backend_name=self.name,
            doc_type_predicted="category_certificate",
            doc_type_confidence=0.90,
            fields=[
                ExtractedFieldPayload(
                    field_name="certificate_validity",
                    raw_value="2020-01-01",
                    normalized_value={"expiry": "2020-01-01"},
                    confidence=0.90,
                    page_number=1,
                    expires_on=date.today() - timedelta(days=30),
                )
            ],
        )


def test_upload_and_fetch_processed_document(tmp_path):
    app = create_app()
    app.config["UPLOAD_STORAGE_DIR"] = str(tmp_path)
    app.config["DOCUMENT_EXTRACTOR"] = FakeHighConfidenceExtractor()

    with app.app_context():
        db.create_all()
        client = app.test_client()

        payload = {"file": (io.BytesIO(b"%PDF-1.4 fake test pdf"), "income_cert.pdf")}
        resp = client.post("/api/profiles/99/documents", data=payload, content_type="multipart/form-data")
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["processing_status"] == "processed"
        assert data["doc_type_predicted"] == "income_certificate"
        assert data["fields_extracted"] == 1

        doc_id = data["document_id"]
        get_resp = client.get(f"/api/documents/{doc_id}")
        assert get_resp.status_code == 200
        fetched = get_resp.get_json()
        assert fetched["fields"][0]["verified_status"] == "unverified"

        # Clean up test document row
        doc = db.session.get(UploadedDocument, doc_id)
        if doc:
            db.session.delete(doc)
            db.session.commit()


def test_expired_field_routes_to_needs_review(tmp_path):
    app = create_app()
    app.config["UPLOAD_STORAGE_DIR"] = str(tmp_path)
    app.config["DOCUMENT_EXTRACTOR"] = FakeExpiredExtractor()

    with app.app_context():
        db.create_all()
        client = app.test_client()

        payload = {"file": (io.BytesIO(b"fake-image-bytes"), "old_cert.png")}
        resp = client.post("/api/profiles/99/documents", data=payload, content_type="multipart/form-data")
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["processing_status"] == "needs_review"
        assert any(fl["flag_type"] == "expired_document" for fl in data["review_flags"])

        doc = db.session.get(UploadedDocument, data["document_id"])
        if doc:
            db.session.delete(doc)
            db.session.commit()


def test_upload_rejects_invalid_extension(tmp_path):
    app = create_app()
    app.config["UPLOAD_STORAGE_DIR"] = str(tmp_path)

    with app.app_context():
        client = app.test_client()
        payload = {"file": (io.BytesIO(b"echo hi"), "script.exe")}
        resp = client.post("/api/profiles/99/documents", data=payload, content_type="multipart/form-data")
        assert resp.status_code == 400


def test_profile_name_mismatch_flag():
    fields = [ExtractedFieldPayload(field_name="applicant_name", raw_value="Different Name", confidence=0.9)]
    flags = check_profile_field_consistency("Palak Patil", fields)
    assert len(flags) == 1
    assert flags[0]["flag_type"] == "profile_mismatch"