from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.services.mental_health.mental_health_nlp import MentalHealthTextAnalyzer
from app.services.mental_health.mental_health_support import (
    MentalHealthSupportEngine,
    assess_severity_and_safety,
)


def _find_data_dir() -> Path:
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        candidate = ancestor / "datasets" / "mental_health"
        if (candidate / "01_emotion_concern_texts.csv").exists():
            return candidate
    raise FileNotFoundError("Could not locate datasets/mental_health directory.")


DATA_DIR = _find_data_dir()


@pytest.fixture(scope="module")
def analyzer() -> MentalHealthTextAnalyzer:
    return MentalHealthTextAnalyzer(dataset_path=DATA_DIR / "01_emotion_concern_texts.csv")


@pytest.fixture(scope="module")
def engine() -> MentalHealthSupportEngine:
    return MentalHealthSupportEngine(
        catalogue_path=DATA_DIR / "03_intervention_catalogue.csv",
        checkins_path=DATA_DIR / "04_mood_stress_checkins.csv",
        feedback_path=DATA_DIR / "05_intervention_feedback_followup.csv",
    )


def test_emotion_and_concern_detection_separates_signals(analyzer: MentalHealthTextAnalyzer):
    exam_out = analyzer.predict("I'm stressed about upcoming exams and can't sleep well.")
    assert exam_out["primary_emotion"] is not None
    assert exam_out["primary_concern"] == "Academic stress"
    assert "not a medical or psychiatric diagnosis" in exam_out["disclaimer"].lower()

    empty_out = analyzer.predict("   ")
    assert empty_out["primary_emotion"] is None
    assert empty_out["top_concerns"] == []


def test_urgent_safety_bypasses_routine_wellness_plan(engine: MentalHealthSupportEngine):
    sev = assess_severity_and_safety(
        user_text="I feel like hurting myself and don't want to be here.",
        stress_intensity_0_10=9,
        self_harm_thoughts_indicator=True,
    )
    assert sev["support_priority"] == "urgent_safety_concern"
    assert sev["requires_immediate_escalation"] is True
    assert len(sev["helplines"]) > 0

    resp = engine.build_support_response(
        user_id="USR_002",
        user_text="I feel like hurting myself and don't want to be here.",
        concern_category="Depressive symptoms",
        primary_emotion="Hopelessness",
        assessment=sev,
    )
    assert resp["mode"] == "urgent_safety_escalation"
    assert resp["wellness_plan"] == []
    assert resp["independent_of_fertility_module"] is True
    assert resp["private_by_default"] is True


def test_physical_red_flag_and_concern_specific_interventions(engine: MentalHealthSupportEngine):
    sev = assess_severity_and_safety(
        user_text="I have chest pain and shortness of breath during a stressful week.",
        stress_intensity_0_10=7,
        daily_functioning_impact_0_10=6,
    )
    assert sev["physical_medical_check_recommended"] is True

    recs = engine.recommend_interventions(
        query_text="overwhelmed by workload and burnout",
        concern_category="Burnout",
        top_k=3,
    )
    assert len(recs) == 3
    assert all(r["concern_category"] == "Burnout" for r in recs)


def test_mood_trend_and_non_recovery_feedback_rule(engine: MentalHealthSupportEngine):
    trend = engine.summarize_user_mood_trend("USR_001")
    assert trend["checkin_count"] == 5
    assert "correlation does not prove causation" in trend["caution"].lower()

    fb = engine.evaluate_feedback_adjustment("USR_001")
    assert fb["persisting_support_need"] is True
    assert fb["next_action"] == "adjust_plan_and_offer_professional_support_if_needed"


def test_mental_health_fastapi_routes_and_db_persistence():
    with TestClient(app) as client:
        plan_res = client.post(
            "/mental-health/support-plan",
            headers={"X-User-Id": "USR_001"},
            json={
                "user_text": "I feel drained from exams and lack of sleep.",
                "stress_intensity_0_10": 6,
                "sleep_duration_hours": 5.5,
            },
        )
        assert plan_res.status_code == 200
        body = plan_res.json()
        assert body["plan_record_id"] >= 1
        assert body["support_response"]["independent_of_fertility_module"] is True
        assert body["support_response"]["private_by_default"] is True

        urgent_res = client.post(
            "/mental-health/support-plan",
            headers={"X-User-Id": "USR_002"},
            json={
                "user_text": "I can't go on anymore and feel like hurting myself.",
                "self_harm_thoughts_indicator": True,
            },
        )
        assert urgent_res.status_code == 200
        assert urgent_res.json()["support_response"]["mode"] == "urgent_safety_escalation"
        assert urgent_res.json()["support_response"]["wellness_plan"] == []

        c_res = client.post(
            "/mental-health/checkins",
            headers={"X-User-Id": "USR_PYTEST_ISO"},
            json={
                "user_text": "Steady day, practiced breathing exercises.",
                "mood_rating_0_10": 7,
                "stress_intensity_0_10": 4,
                "sleep_duration_hours": 7.5,
            },
        )
        assert c_res.status_code == 200
        assert c_res.json()["private_by_default"] is True

        f_res = client.post(
            "/mental-health/feedback",
            headers={"X-User-Id": "USR_PYTEST_ISO"},
            json={
                "intervention_id": "INT_001",
                "completion_status": "completed",
                "helpfulness_rating_1_5": 4,
                "continued_support_required": True,
            },
        )
        assert f_res.status_code == 200
        assert f_res.json()["next_action"] == "adjust_plan_and_offer_professional_support_if_needed"

        trends_res = client.get("/mental-health/trends/USR_PYTEST_ISO")
        assert trends_res.status_code == 200
        t_body = trends_res.json()
        assert t_body["mood_trend"]["persisted_checkin_count"] >= 1
        assert t_body["feedback_adjustment"]["persisted_feedback_count"] >= 1
        assert t_body["feedback_adjustment"]["next_action"] == "adjust_plan_and_offer_professional_support_if_needed"
