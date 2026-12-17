import importlib.util
import pathlib

_HERE = pathlib.Path(__file__).resolve().parent
_ADAPTER_PATH = _HERE / "finance_coordinator_adapter.py"
_SPEC = importlib.util.spec_from_file_location("finance_coordinator_adapter", _ADAPTER_PATH)
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

to_coordinator_format = _MOD.to_coordinator_format
to_career_inputs = _MOD.to_career_inputs
from_career = _MOD.from_career


def test_finance_maps_to_coordinator_contract_and_coarse_career_inputs():
    career_out = {
        "submodule": "Career",
        "assessment": "reentry_support_needed",
        "flags": ["high_skill_gap", "maternity_rights_triggered"],
        "details": {"effective_weekly_hours": 5},
    }
    out = to_coordinator_format(
        recommendations_result={
            "eligible": [{"opportunity_id": 3, "name": "New Swarnima Scheme", "relevance_score": 0.85}],
        },
        readiness_result={
            "overall_readiness_status": "action_required",
            "readiness_percentage": 50.0,
            "supported_count": 1,
            "total_requirements": 2,
            "requirement_items": [
                {"requirement_code": "REQ_PAN_IDENTITY", "match_status": "supported"},
                {"requirement_code": "REQ_FAMILY_INCOME_PROOF", "match_status": "missing"},
            ],
        },
        plan_result={
            "total_estimated_days": 10,
            "total_estimated_cost": 1500.0,
            "available_days": 30,
            "available_budget": 500.0,
        },
        career_context=career_out,
        generated_at="2026-12-17T10:47:00+05:30",
    )

    assert out["submodule"] == "Finance"
    assert out["assessment"] == "readiness_action_required"
    assert out["timestamp"] == "2026-12-17"
    assert out["source"]["contract_version"] == "coordinator-draft-0.1"
    assert "missing_critical_documents" in out["flags"]
    assert "budget_constraint_detected" in out["flags"]
    assert "maternity_finance_planning_active" in out["flags"]

    career_in = to_career_inputs(out)
    assert career_in["budget_constrained"] is True
    assert career_in["upskilling_budget_band_inr"] == "0_to_500_inr"
    assert "total_estimated_cost" not in career_in

    mapped_career = from_career(career_out)
    assert mapped_career["maternity_leave_planning_needed"] is True
    assert mapped_career["upskilling_active"] is True


def test_finance_paused_insufficient_and_error_states():
    paused = to_coordinator_format(is_paused=True)
    ins = to_coordinator_format(status="insufficient_data")
    err = to_coordinator_format(status="error")

    assert paused["assessment"] == "paused"
    assert paused["confidence_label"] is None
    assert paused["flags"] == [] and paused["details"] == {}
    assert to_career_inputs(paused) == {
        "paused": True,
        "budget_constrained": False,
        "upskilling_budget_band_inr": "unknown",
    }
    assert ins["assessment"] == "insufficient_data"
    assert ins["confidence_label"] is None
    assert err["assessment"] == "error"
    assert "invalid_input" in err["flags"]