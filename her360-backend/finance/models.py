from datetime import datetime, timezone
from sqlalchemy.dialects.postgresql import JSONB
from extensions import db

class WomanProfile(db.Model):
    __tablename__ = "woman_profiles"
    id = db.Column(db.Integer, primary_key=True)
    profile_name = db.Column(db.String(80), nullable=False, default="Demo profile")
    age = db.Column(db.Integer, nullable=False)
    state = db.Column(db.String(80))
    employment_status = db.Column(db.String(40))
    monthly_income_range = db.Column(db.String(40))
    financial_goals = db.Column(JSONB, nullable=False, default=list)
    preferences = db.Column(JSONB, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class Opportunity(db.Model):
    __tablename__ = "opportunities"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(30), nullable=False)
    subcategory = db.Column(db.String(80))
    provider = db.Column(db.String(160))
    description = db.Column(db.Text)
    details = db.Column(JSONB, nullable=False, default=dict)
    active = db.Column(db.Boolean, nullable=False, default=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class EligibilityRule(db.Model):
    __tablename__ = "eligibility_rules"
    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False)
    attribute_name = db.Column(db.String(80), nullable=False)
    operator = db.Column(db.String(20), nullable=False)
    expected_value = db.Column(JSONB, nullable=False)
    mandatory = db.Column(db.Boolean, nullable=False, default=True)
    rule_group = db.Column(db.String(40), nullable=False, default="default")
    source_note = db.Column(db.Text)
    opportunity = db.relationship("Opportunity", backref=db.backref("rules", cascade="all, delete-orphan"))

class OpportunitySource(db.Model):
    __tablename__ = "opportunity_sources"

    id = db.Column(db.Integer, primary_key=True)

    opportunity_id = db.Column(
        db.Integer,
        db.ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False
    )

    source_title = db.Column(db.String(200), nullable=False)
    source_url = db.Column(db.Text, nullable=False)

    source_type = db.Column(
        db.String(40),
        nullable=False,
        default="official"
    )

    verified_on = db.Column(db.Date)

    status = db.Column(
        db.Text,
        nullable=False,
        default="needs_verification"
    )

    opportunity = db.relationship(
        "Opportunity",
        backref=db.backref("sources", cascade="all, delete-orphan")
    )