from datetime import datetime, timezone
from sqlalchemy.dialects.postgresql import JSONB
from extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


class SchemeRequirement(db.Model):
    __tablename__ = "scheme_requirements"

    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, nullable=False, index=True)
    requirement_code = db.Column(db.String(64), nullable=False)
    requirement_type = db.Column(db.String(64), nullable=False)  # identity | income | category | business | bank
    description = db.Column(db.Text, nullable=False)
    mandatory = db.Column(db.Boolean, nullable=False, default=True)

    # e.g., ["pan_card", "category_certificate"]
    accepted_doc_types = db.Column(JSONB, nullable=False, default=list)
    alternative_doc_types = db.Column(JSONB, nullable=False, default=list)

    # Optional field-level checks, e.g., {"required_fields": ["pan_number"], "max_age_days": 365}
    validation_spec = db.Column(JSONB, nullable=False, default=dict)

    source_reference = db.Column(db.String(255), nullable=True)
    confidence_status = db.Column(db.String(32), nullable=False, default="confirmed")  # confirmed | ambiguous | unverified
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)


class RequirementEvidenceMatch(db.Model):
    __tablename__ = "requirement_evidence_matches"

    id = db.Column(db.Integer, primary_key=True)
    profile_id = db.Column(db.Integer, nullable=False, index=True)
    opportunity_id = db.Column(db.Integer, nullable=False, index=True)
    requirement_id = db.Column(
        db.Integer,
        db.ForeignKey("scheme_requirements.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id = db.Column(db.Integer, nullable=True, index=True)

    # supported | missing | expired | inconsistent | needs_review
    match_status = db.Column(db.String(32), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    details = db.Column(JSONB, nullable=True)
    evaluated_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)