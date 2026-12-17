import sys, pathlib, json
from datetime import date
import pytest

ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "models" / "fertility").exists())
sys.path.insert(0, str(ROOT / "models" / "fertility" / "ovulation_predictor"))
sys.path.insert(0, str(ROOT / "integration" / "fertility"))
import ovulation_service as svc
import ovulation_coordinator_adapter as ad

ART = {"model_version": "test-v0", "offset_days": -13.3333, "interval_half_width_days": 3.67}
TODAY = date(2026, 11, 27)


def run(**kw):
    payload = {"user_id": "u1", "last_period_date": "2026-11-10", "previous_cycle_lengths": [28, 28, 28]}
    payload.update(kw)
    return ad.to_coordinator_format(svc.predict_ovulation(payload, artefact=ART, today=TODAY))


def test_success_maps_to_common_format():
    r = run()
    assert r["submodule"] == "Fertility" and r["assessment"] == "ovulation_estimate_available"
    assert r["confidence_label"] == "moderate"
    assert r["contributing_factors"] == ["previous_cycle_lengths"]
    assert r["details"]["estimated_ovulation_day"] == 15
    assert r["timestamp"] == r["generated_at"][:10] and len(r["timestamp"]) == 10
    assert r["recommendations"] == []
    assert ad.ESTIMATE_LIMITATION in r["limitations"]
    assert r["source"]["contract_version"] == ad.CONTRACT_VERSION and r["source"]["model_version"] == "test-v0"


def test_no_numeric_confidence_field_exists():
    assert "confidence" not in run()          # agreed: only confidence_label, no invented number


def test_warning_codes_become_lowercase_flags():
    r = run(previous_cycle_lengths=[24, 33, 26], cycle_regularity="irregular")
    assert "high_cycle_variation" in r["flags"] and "irregular_cycles_reported" in r["flags"]
    assert "estimate_only" not in r["flags"]
    assert r["confidence_label"] == "low"


def test_insufficient_history_has_no_estimate():
    r = run(previous_cycle_lengths=[])
    assert r["assessment"] == "insufficient_history" and r["details"] == {} and r["confidence_label"] is None
    assert "insufficient_history" in r["flags"]


@pytest.mark.parametrize("state", ["active_pregnancy", "loss_confirmed", "postpartum"])
def test_paused_output_reveals_no_reason(state):
    r = run(reproductive_state=state)
    assert r["assessment"] == "paused" and r["flags"] == ["paused"]
    assert r["details"] == {} and r["confidence_label"] is None and r["limitations"] == []
    text = json.dumps(r).lower()
    for word in ["loss", "pregnan", "postpartum", "miscarriage"]:
        assert word not in text


def test_error_maps_to_error_assessment():
    r = run(last_period_date="not-a-date")
    assert r["assessment"] == "error" and "invalid_input" in r["flags"] and r["details"] == {}


def test_pcos_is_flagged_and_confidence_is_low():
    r = run(pcos_diagnosis_status="confirmed")
    assert "pcos_not_modelled" in r["flags"] and r["confidence_label"] == "low"
