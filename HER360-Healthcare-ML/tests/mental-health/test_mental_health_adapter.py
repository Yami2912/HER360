import importlib.util
import pathlib

_ROOT = next(
    p for p in pathlib.Path(__file__).resolve().parents
    if (p / "integration" / "mental-health").exists()
)
_ADAPTER_PATH = _ROOT / "integration" / "mental-health" / "mental_health_coordinator_adapter.py"
_SPEC = importlib.util.spec_from_file_location("mental_health_coordinator_adapter", _ADAPTER_PATH)
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)
to_coordinator_format = _MOD.to_coordinator_format


def test_routine_support_maps_to_common_contract():
    out = to_coordinator_format(
        nlp_result={
            "primary_emotion": "Nervousness",
            "top_emotions": [{"label": "Nervousness", "score": 0.62}],
            "primary_concern": "Anxiety-related concerns",
        },
        assessment={
            "tier": "moderate_concern",
            "signals": ["high_stress_or_functional_impact", "short_sleep_duration"],
        },
        plan={
            "mode": "guided_support_plan",
            "detected_emotion": "Nervousness",
            "detected_concern": "Anxiety-related concerns",
            "support_priority": "moderate",
        },
        generated_at="2026-12-05T16:00:00+00:00",
    )
    assert out["submodule"] == "Mental Health"
    assert out["assessment"] == "moderate_support_available"
    assert out["confidence_label"] == "high"
    assert out["flags"] == ["high_stress_or_functional_impact", "short_sleep_duration"]
    assert out["recommendations"] == ["continue_guided_wellbeing_support"]
    assert out["details"]["urgent_safety"] is False
    assert out["source"]["contract_version"] == "coordinator-draft-0.1"


def test_urgent_safety_concern_maps_to_urgent_recommendation():
    out = to_coordinator_format(
        assessment={
            "tier": "urgent_safety_concern",
            "signals": ["urgent_safety_indicator_present"],
        },
        plan={"support_priority": "urgent", "mode": "crisis_escalation"},
    )
    assert out["assessment"] == "urgent_support_recommended"
    assert "urgent_safety_indicator_present" in out["flags"]
    assert out["recommendations"] == ["urgent_helpline_and_professional_support"]
    assert out["details"]["urgent_safety"] is True


def test_persisting_feedback_and_rejections_surface_flags():
    out = to_coordinator_format(
        summary_bundle={
            "feedback_adjustment": {
                "persisting_support_need": True,
                "rejected_count": 1,
                "next_action": "adjust_plan_and_offer_professional_support_if_needed",
            }
        }
    )
    assert "persisting_support_need" in out["flags"]
    assert "rejected_interventions_present" in out["flags"]
    assert out["recommendations"] == ["adjust_plan_and_offer_professional_support_if_needed"]


def test_insufficient_and_error_states_have_no_confidence_label():
    ins = to_coordinator_format(status="insufficient_data")
    err = to_coordinator_format(status="error")
    assert ins["assessment"] == "insufficient_data"
    assert ins["confidence_label"] is None
    assert err["assessment"] == "error"
    assert "invalid_input" in err["flags"]
