from datetime import datetime, timezone
from sqlalchemy.dialects.postgresql import JSONB
from extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


class UploadedDocument(db.Model):
    __tablename__ = "uploaded_documents"

    id = db.Column(db.Integer, primary_key=True)
    profile_id = db.Column(db.Integer, nullable=False, index=True)
    original_filename = db.Column(db.String(255), nullable=False)
    storage_path = db.Column(db.String(512), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    sha256_hash = db.Column(db.String(64), nullable=False, index=True)

    doc_type_predicted = db.Column(db.String(100), nullable=True)
    doc_type_confidence = db.Column(db.Float, nullable=True)
    extractor_backend = db.Column(db.String(100), nullable=True)

    # uploaded | processed | needs_review | failed
    processing_status = db.Column(db.String(32), nullable=False, default="uploaded")
    error_message = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)

    fields = db.relationship(
        "ExtractedEvidenceField",
        backref="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    flags = db.relationship(
        "DocumentReviewFlag",
        backref="document",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class ExtractedEvidenceField(db.Model):
    __tablename__ = "extracted_evidence_fields"

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(
        db.Integer,
        db.ForeignKey("uploaded_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    field_name = db.Column(db.String(100), nullable=False)
    raw_value = db.Column(db.Text, nullable=True)
    normalized_value = db.Column(JSONB, nullable=True)
    confidence = db.Column(db.Float, nullable=False, default=0.0)

    # Location & validity metadata for explainability and temporal checks
    page_number = db.Column(db.Integer, nullable=True)
    bbox = db.Column(JSONB, nullable=True)  # e.g., [x0, y0, x1, y1]
    valid_from = db.Column(db.Date, nullable=True)
    expires_on = db.Column(db.Date, nullable=True)

    # Never auto-mark as verified when confidence is low or conflicts exist
    verified_status = db.Column(db.String(32), nullable=False, default="unverified")
    reviewed_by_user = db.Column(db.Boolean, nullable=False, default=False)


class DocumentReviewFlag(db.Model):
    __tablename__ = "document_review_flags"

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(
        db.Integer,
        db.ForeignKey("uploaded_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # low_confidence | missing_key_field | expired_document | profile_mismatch | cross_check_conflict
    flag_type = db.Column(db.String(64), nullable=False)
    severity = db.Column(db.String(16), nullable=False, default="medium")  # low | medium | high
    message = db.Column(db.Text, nullable=False)
    details = db.Column(JSONB, nullable=True)
    resolved = db.Column(db.Boolean, nullable=False, default=False)