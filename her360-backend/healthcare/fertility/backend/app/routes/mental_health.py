from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.mental_health import (
    MentalHealthCheckIn,
    MentalHealthFeedback,
    MentalHealthPlanRecord,
)
from app.services.mental_health.mental_health_nlp import MentalHealthTextAnalyzer
from app.services.mental_health.mental_health_support import (
    MentalHealthSupportEngine,
    assess_severity_and_safety,
)

router = APIRouter(prefix="/mental-health", tags=["mental-health"])

_analyzer: MentalHealthTextAnalyzer | None = None
_engine: MentalHealthSupportEngine | None = None


def _get_analyzer() -> MentalHealthTextAnalyzer:
    global _analyzer
    if _analyzer is None:
        _analyzer = MentalHealthTextAnalyzer()
    return _analyzer


def _get_engine() -> MentalHealthSupportEngine:
    global _engine
    if _engine is None:
        _engine = MentalHealthSupportEngine()
    return _engine


class MentalHealthCheckInRequest(BaseModel):
    user_text: str = Field(..., min_length=1)
    stress_intensity_0_10: int | float | None = Field(default=None, ge=0, le=10)
    mood_rating_0_10: int | float | None = Field(default=None, ge=0, le=10)
    symptom_duration_days: int | float | None = Field(default=None, ge=0)
    sleep_duration_hours: int | float | None = Field(default=None, ge=0, le=24)
    daily_functioning_impact_0_10: int | float | None = Field(default=None, ge=0, le=10)
    worsening_symptoms: bool = False
    self_harm_thoughts_indicator: bool = False
    immediate_safety_concern: bool = False
    checkin_date: str | None = None


class MentalHealthFeedbackRequest(BaseModel):
    intervention_id: str | None = None
    completion_status: Literal["completed", "partially_completed", "skipped", "rejected"]
    helpfulness_rating_1_5: int | None = Field(default=None, ge=1, le=5)
    rejection_reason: str | None = Field(default=None, max_length=128)
    continued_support_required: bool = False


@router.post("/support-plan")
def create_support_plan(
    payload: MentalHealthCheckInRequest,
    x_user_id: str = Header(default="USR_001", alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> dict:
    nlp_result = _get_analyzer().predict(payload.user_text)
    assessment = assess_severity_and_safety(
        user_text=payload.user_text,
        stress_intensity_0_10=payload.stress_intensity_0_10,
        symptom_duration_days=payload.symptom_duration_days,
        sleep_duration_hours=payload.sleep_duration_hours,
        daily_functioning_impact_0_10=payload.daily_functioning_impact_0_10,
        worsening_symptoms=payload.worsening_symptoms,
        self_harm_thoughts_indicator=payload.self_harm_thoughts_indicator,
        immediate_safety_concern=payload.immediate_safety_concern,
    )
    plan = _get_engine().build_support_response(
        user_id=x_user_id,
        user_text=payload.user_text,
        concern_category=nlp_result["primary_concern"] or "Anxiety-related concerns",
        primary_emotion=nlp_result["primary_emotion"] or "Nervousness",
        assessment=assessment,
    )

    plan_row = MentalHealthPlanRecord(
        user_id=x_user_id,
        mode=plan["mode"],
        detected_emotion=plan["detected_emotion"],
        detected_concern=plan["detected_concern"],
        support_priority=plan["support_priority"],
        plan_payload=plan,
    )
    db.add(plan_row)
    db.commit()
    db.refresh(plan_row)

    return {
        "plan_record_id": plan_row.id,
        "nlp_signals": nlp_result,
        "severity_assessment": assessment,
        "support_response": plan,
    }


@router.post("/checkins")
def log_checkin(
    payload: MentalHealthCheckInRequest,
    x_user_id: str = Header(default="USR_001", alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> dict:
    nlp_result = _get_analyzer().predict(payload.user_text)
    assessment = assess_severity_and_safety(
        user_text=payload.user_text,
        stress_intensity_0_10=payload.stress_intensity_0_10,
        symptom_duration_days=payload.symptom_duration_days,
        sleep_duration_hours=payload.sleep_duration_hours,
        daily_functioning_impact_0_10=payload.daily_functioning_impact_0_10,
        worsening_symptoms=payload.worsening_symptoms,
        self_harm_thoughts_indicator=payload.self_harm_thoughts_indicator,
        immediate_safety_concern=payload.immediate_safety_concern,
    )

    stress_val = float(payload.stress_intensity_0_10) if payload.stress_intensity_0_10 is not None else 5.0
    mood_val = (
        float(payload.mood_rating_0_10)
        if payload.mood_rating_0_10 is not None
        else max(0.0, round(10.0 - stress_val, 1))
    )
    sleep_val = float(payload.sleep_duration_hours) if payload.sleep_duration_hours is not None else 7.0

    row = MentalHealthCheckIn(
        user_id=x_user_id,
        checkin_date=payload.checkin_date or date.today().isoformat(),
        mood_rating_0_10=mood_val,
        stress_rating_0_10=stress_val,
        sleep_duration_hours=sleep_val,
        primary_emotion=nlp_result["primary_emotion"],
        concern_category=nlp_result["primary_concern"],
        support_priority=assessment["support_priority"],
        note_summary=payload.user_text[:280],
        private_by_default=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return {
        "checkin_id": row.id,
        "user_id": row.user_id,
        "checkin_date": row.checkin_date,
        "mood_rating_0_10": row.mood_rating_0_10,
        "stress_rating_0_10": row.stress_rating_0_10,
        "sleep_duration_hours": row.sleep_duration_hours,
        "support_priority": row.support_priority,
        "private_by_default": row.private_by_default,
    }


@router.post("/feedback")
def log_feedback(
    payload: MentalHealthFeedbackRequest,
    x_user_id: str = Header(default="USR_001", alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> dict:
    row = MentalHealthFeedback(
        user_id=x_user_id,
        intervention_id=payload.intervention_id,
        completion_status=payload.completion_status,
        helpfulness_rating_1_5=payload.helpfulness_rating_1_5,
        rejection_reason=payload.rejection_reason,
        continued_support_required=payload.continued_support_required,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    if payload.continued_support_required:
        next_action = "adjust_plan_and_offer_professional_support_if_needed"
    elif payload.completion_status == "rejected":
        next_action = "offer_shorter_or_alternative_intervention_type"
    else:
        next_action = "continue_current_support_pace_and_recheck_distress"

    return {
        "feedback_id": row.id,
        "user_id": row.user_id,
        "completion_status": row.completion_status,
        "continued_support_required": row.continued_support_required,
        "next_action": next_action,
        "note": "Completing an activity does not automatically mean underlying distress is resolved.",
    }


@router.get("/trends/{user_id}")
def get_mood_trends(user_id: str, db: Session = Depends(get_db)) -> dict:
    engine = _get_engine()
    base_trend = engine.summarize_user_mood_trend(user_id)
    base_feedback = engine.evaluate_feedback_adjustment(user_id)

    db_checkins = (
        db.query(MentalHealthCheckIn)
        .filter(MentalHealthCheckIn.user_id == user_id)
        .order_by(MentalHealthCheckIn.id.asc())
        .all()
    )
    db_feedback = (
        db.query(MentalHealthFeedback)
        .filter(MentalHealthFeedback.user_id == user_id)
        .order_by(MentalHealthFeedback.id.asc())
        .all()
    )

    total_checkins = int(base_trend.get("checkin_count", 0)) + len(db_checkins)
    total_feedback = int(base_feedback.get("records", 0)) + len(db_feedback)
    persisting_need = bool(base_feedback.get("persisting_support_need", False)) or any(
        fb.continued_support_required for fb in db_feedback
    )
    rejected_total = int(base_feedback.get("rejected_count", 0)) + sum(
        1 for fb in db_feedback if fb.completion_status == "rejected"
    )

    if total_feedback == 0:
        resolved_next_action = "collect_initial_feedback"
    elif persisting_need:
        resolved_next_action = "adjust_plan_and_offer_professional_support_if_needed"
    elif rejected_total > 0:
        resolved_next_action = "offer_shorter_or_alternative_intervention_type"
    else:
        resolved_next_action = "continue_current_support_pace"

    return {
        "mood_trend": {
            **base_trend,
            "total_checkins_including_persisted": total_checkins,
            "persisted_checkin_count": len(db_checkins),
        },
        "feedback_adjustment": {
            **base_feedback,
            "total_records_including_persisted": total_feedback,
            "persisting_support_need": persisting_need,
            "persisted_feedback_count": len(db_feedback),
            "next_action": resolved_next_action,
        },
    }
