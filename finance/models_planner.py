from datetime import datetime, timezone
from sqlalchemy.dialects.postgresql import JSONB
from extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


class PreparationPlan(db.Model):
    __tablename__ = "preparation_plans"

    id = db.Column(db.Integer, primary_key=True)
    profile_id = db.Column(db.Integer, nullable=False, index=True)
    opportunity_ids = db.Column(JSONB, nullable=False, default=list)

    # Optional user constraints
    available_days = db.Column(db.Integer, nullable=True)
    available_budget = db.Column(db.Float, nullable=True)

    # Summary metrics for evaluation and explainability
    planner_strategy = db.Column(db.String(64), nullable=False, default="constraint_priority_v1")
    total_estimated_days = db.Column(db.Integer, nullable=False, default=0)
    total_estimated_cost = db.Column(db.Float, nullable=False, default=0.0)
    duplicate_actions_avoided = db.Column(db.Integer, nullable=False, default=0)
    within_constraints = db.Column(db.Boolean, nullable=False, default=True)
    summary_notes = db.Column(JSONB, nullable=False, default=list)

    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)

    tasks = db.relationship(
        "PreparationTask",
        backref="plan",
        cascade="all, delete-orphan",
        order_by="PreparationTask.sequence_order",
        lazy="selectin",
    )


class PreparationTask(db.Model):
    __tablename__ = "preparation_tasks"

    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(
        db.Integer,
        db.ForeignKey("preparation_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_order = db.Column(db.Integer, nullable=False)
    action_key = db.Column(db.String(128), nullable=False)
    action_type = db.Column(db.String(32), nullable=False)  # upload_doc | renew_doc | resolve_conflict | manual_review | obtain_doc
    title = db.Column(db.String(255), nullable=False)

    # Which opportunities & requirements this single action advances
    target_opportunity_ids = db.Column(JSONB, nullable=False, default=list)
    addressed_requirement_codes = db.Column(JSONB, nullable=False, default=list)
    depends_on_action_keys = db.Column(JSONB, nullable=False, default=list)

    estimated_days = db.Column(db.Integer, nullable=False, default=1)
    estimated_cost = db.Column(db.Float, nullable=False, default=0.0)
    evidence_reusable = db.Column(db.Boolean, nullable=False, default=False)
    included_in_constraints = db.Column(db.Boolean, nullable=False, default=True)

    reason = db.Column(db.Text, nullable=False)
    source_references = db.Column(JSONB, nullable=False, default=list)