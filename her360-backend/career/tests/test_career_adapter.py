import importlib.util
import pathlib

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_ADAPTER_PATH = _ROOT / "integration" / "career_coordinator_adapter.py"
_SPEC = importlib.util.spec_from_file_location("career_coordinator_adapter", _ADAPTER_PATH)
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

to_coordinator_format = _MOD.to_coordinator_format
to_finance_inputs = _MOD.to_finance_inputs
to_healthcare_inputs = _MOD.to_healthcare_inputs
from_healthcare = _MOD.from_healthcare


def test_career_features_map_to_shared_contract():
    out = to_coordinator_format(
        feature_a_result={
            "recommendations": [
                {
                    "onet_soc_code": "15-2051.00",
                    "title": "Data Scientists",
                    "hybrid_score": 0.86,
                    "priority_skill_gaps": ["Mathematics", "Systems Analysis", "Operations Analysis"],
                    "top_hot_tech_to_learn": ["Tableau", "Apache Spark"],
                }
            ],
            "synergy": {"effective_weekly_hours": 5, "free_track_recommended": True},
        },
        feature_b_result={
            "status": "ANSWERED",
            "confidence_score": 0.82,
            "citations": [{"doc_id": "SSC_SEC_60"}],
        },
        feature_c_result={
            "on_paper_skill_score_pct": 86.0,
            "on_camera_delivery_score_pct": 64.0,
            "paper_vs_camera_gap_pct": 22.0,
            "visual_metrics": {"eye_contact_pct": 62.0},
            "audio_and_fluency_metrics": {"vocal_confidence_score": 58.0, "hesitation_pauses": 4},
        },
        generated_at="2026-12-09T14:00:00+00:00",
    )
    assert out["submodule"] == "Career"
    assert out["assessment"] == "reentry_support_needed"
    assert out["confidence_label"] == "high"
    assert out["timestamp"] == "2026-12-09"
    assert out["source"]["contract_version"] == "coordinator-draft-0.1"
    assert "high_skill_gap" in out["flags"]
    assert "pace_capped_by_stress" in out["flags"]
    assert "maternity_rights_triggered" in out["flags"]
    assert "paper_vs_camera_gap_high" in out["flags"]

    fin = to_finance_inputs(out)
    assert fin["maternity_leave_planning_needed"] is True
    assert fin["free_track_preferred"] is True

    hc = to_healthcare_inputs(out)
    assert hc["career_workload_band"] == "low"
    assert hc["interview_hesitation_signal"] is True


def test_from_healthcare_consumes_actual_mental_health_adapter_output():
    mh_coord_output = {
        "submodule": "Mental Health",
        "assessment": "elevated_support_recommended",
        "confidence_label": "high",
        "flags": ["high_stress_or_functional_impact", "short_sleep_duration"],
        "details": {"primary_emotion": "Overwhelmed", "primary_concern": "Stress"},
    }
    signals = from_healthcare([mh_coord_output])
    assert signals["high_stress"] is True
    assert signals["health_load_elevated"] is True
    assert signals["stress_level"] == "high"
    assert "primary_emotion" not in signals


def test_paused_insufficient_and_error_states():
    paused = to_coordinator_format(is_paused=True)
    ins = to_coordinator_format(status="insufficient_data")
    err = to_coordinator_format(status="error")

    assert paused["assessment"] == "paused"
    assert paused["confidence_label"] is None
    assert paused["flags"] == [] and paused["details"] == {}
    assert to_finance_inputs(paused) == {"paused": True}

    assert ins["assessment"] == "insufficient_data"
    assert ins["confidence_label"] is None

    assert err["assessment"] == "error"
    assert "invalid_input" in err["flags"]