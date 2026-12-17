import hashlib
import os
from pathlib import Path
from uuid import uuid4
from flask import Blueprint, current_app, jsonify, request
from werkzeug.utils import secure_filename

from models_documents import DocumentReviewFlag, ExtractedEvidenceField, UploadedDocument

from document_intelligence import StubPlaceholderExtractor, evaluate_extraction_uncertainty
from extensions import db
from models_documents import DocumentReviewFlag, ExtractedEvidenceField, UploadedDocument

documents_bp = Blueprint("documents", __name__, url_prefix="/api")

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/webp",
}


def _get_storage_dir() -> Path:
    base = current_app.config.get("UPLOAD_STORAGE_DIR", r"C:\Dev\her360_uploads")
    path = Path(base)
    path.mkdir(parents=True, exist_ok=True)
    return path


@documents_bp.post("/profiles/<int:profile_id>/documents")
def upload_document(profile_id: int):
    if "file" not in request.files:
        return jsonify({"error": "Missing 'file' in multipart form-data"}), 400

    upload = request.files["file"]
    if not upload.filename:
        return jsonify({"error": "Empty filename"}), 400

    safe_name = secure_filename(upload.filename)
    ext = Path(safe_name).suffix.lower()
    mime = (upload.mimetype or "").lower()

    if ext not in ALLOWED_EXTENSIONS or (mime and mime not in ALLOWED_MIME_TYPES):
        return jsonify({"error": "Unsupported file type. Allowed: PDF, PNG, JPG, JPEG, WEBP."}), 400

    raw_bytes = upload.read()
    if not raw_bytes:
        return jsonify({"error": "Uploaded file is empty"}), 400

    digest = hashlib.sha256(raw_bytes).hexdigest()
    stored_filename = f"p{profile_id}_{uuid4().hex}{ext}"
    stored_path = _get_storage_dir() / stored_filename
    stored_path.write_bytes(raw_bytes)

    extractor = current_app.config.get("DOCUMENT_EXTRACTOR") or StubPlaceholderExtractor()

    doc = UploadedDocument(
        profile_id=profile_id,
        original_filename=safe_name,
        storage_path=str(stored_path),
        mime_type=mime or "application/octet-stream",
        sha256_hash=digest,
        extractor_backend=extractor.name,
        processing_status="uploaded",
    )
    db.session.add(doc)
    db.session.flush()

    try:
        result = extractor.extract(str(stored_path), doc.mime_type)
        doc.doc_type_predicted = result.doc_type_predicted
        doc.doc_type_confidence = result.doc_type_confidence

        for f in result.fields:
            db.session.add(
                ExtractedEvidenceField(
                    document_id=doc.id,
                    field_name=f.field_name,
                    raw_value=f.raw_value,
                    normalized_value=f.normalized_value,
                    confidence=f.confidence,
                    page_number=f.page_number,
                    bbox=f.bbox,
                    valid_from=f.valid_from,
                    expires_on=f.expires_on,
                    verified_status="unverified",
                    reviewed_by_user=False,
                )
            )

        status, flags = evaluate_extraction_uncertainty(result)
        doc.processing_status = status
        for fl in flags:
            db.session.add(
                DocumentReviewFlag(
                    document_id=doc.id,
                    flag_type=fl["flag_type"],
                    severity=fl.get("severity", "medium"),
                    message=fl["message"],
                    details=fl.get("details"),
                    resolved=False,
                )
            )

        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        doc.processing_status = "failed"
        doc.error_message = str(exc)
        db.session.add(doc)
        db.session.commit()
        return jsonify({"error": "Document extraction failed", "document_id": doc.id}), 500

    return jsonify(
        {
            "document_id": doc.id,
            "profile_id": doc.profile_id,
            "doc_type_predicted": doc.doc_type_predicted,
            "doc_type_confidence": doc.doc_type_confidence,
            "processing_status": doc.processing_status,
            "fields_extracted": len(doc.fields),
            "review_flags": [
                {
                    "flag_type": fl.flag_type,
                    "severity": fl.severity,
                    "message": fl.message,
                }
                for fl in doc.flags
            ],
        }
    ), 201


@documents_bp.get("/documents/<int:document_id>")
def get_document(document_id: int):
    doc = db.session.get(UploadedDocument, document_id)
    if not doc:
        return jsonify({"error": "Document not found"}), 404

    return jsonify(
        {
            "document_id": doc.id,
            "profile_id": doc.profile_id,
            "original_filename": doc.original_filename,
            "doc_type_predicted": doc.doc_type_predicted,
            "doc_type_confidence": doc.doc_type_confidence,
            "extractor_backend": doc.extractor_backend,
            "processing_status": doc.processing_status,
            "fields": [
                {
                    "id": f.id,
                    "field_name": f.field_name,
                    "raw_value": f.raw_value,
                    "normalized_value": f.normalized_value,
                    "confidence": f.confidence,
                    "page_number": f.page_number,
                    "bbox": f.bbox,
                    "expires_on": f.expires_on.isoformat() if f.expires_on else None,
                    "verified_status": f.verified_status,
                    "reviewed_by_user": f.reviewed_by_user,
                }
                for f in doc.fields
            ],
            "flags": [
                {
                    "id": fl.id,
                    "flag_type": fl.flag_type,
                    "severity": fl.severity,
                    "message": fl.message,
                    "resolved": fl.resolved,
                }
                for fl in doc.flags
            ],
        }
    )


# HER360 integration fix: moved below the blueprint definition (it was attached to a blueprint that was
# replaced a few lines later, so the route never existed). Same URL: /api/documents/<id>/flags/<id>/resolve
@documents_bp.post("/documents/<int:document_id>/flags/<int:flag_id>/resolve")
def resolve_document_flag(document_id: int, flag_id: int):
    doc = db.session.get(UploadedDocument, document_id)
    if not doc:
        return jsonify({"error": "Document not found"}), 404

    flag = db.session.get(DocumentReviewFlag, flag_id)
    if not flag or flag.document_id != doc.id:
        return jsonify({"error": "Review flag not found for document"}), 404

    payload = request.get_json(silent=True) or {}
    field_id = payload.get("field_id")
    if field_id is not None:
        field = db.session.get(ExtractedEvidenceField, field_id)
        if field and field.document_id == doc.id:
            field.reviewed_by_user = True
            field.verified_status = "verified"

    flag.resolved = True

    remaining_unresolved = any(not f.resolved for f in (doc.flags or []))
    if not remaining_unresolved and doc.processing_status == "needs_review":
        doc.processing_status = "processed"

    db.session.commit()
    return jsonify({
        "document_id": doc.id,
        "flag_id": flag.id,
        "resolved": flag.resolved,
        "processing_status": doc.processing_status,
    }), 200
