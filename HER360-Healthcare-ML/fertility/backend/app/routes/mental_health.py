from fastapi import APIRouter, Header
from pydantic import BaseModel, Field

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
    symptom_duration_days: int | float | None = Field(default=None, ge=0)
    sleep_duration_hours: int | float | None = Field(default=None, ge=0, le=24)
    daily_functioning_impact_0_10: int | float | None = Field(default=None, ge=0, le=10)
    worsening_symptoms: bool = False
    self_harm_thoughts_indicator: bool = False
    immediate_safety_concern: bool = False


@router.post("/support-plan")
def create_support_plan(
    payload: MentalHealthCheckInRequest,
    x_user_id: str = Header(default="USR_001", alias="X-User-Id"),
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
    return {
        "nlp_signals": nlp_result,
        "severity_assessment": assessment,
        "support_response": plan,
    }


@router.get("/trends/{user_id}")
def get_mood_trends(user_id: str) -> dict:
    engine = _get_engine()
    return {
        "mood_trend": engine.summarize_user_mood_trend(user_id),
        "feedback_adjustment": engine.evaluate_feedback_adjustment(user_id),
    }
