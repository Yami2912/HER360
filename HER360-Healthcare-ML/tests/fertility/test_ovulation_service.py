import sys, pathlib, json
from datetime import date
import pytest

ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "models" / "fertility").exists())
sys.path.insert(0, str(ROOT / "models" / "fertility" / "ovulation_predictor"))
import ovulation_service as svc

ART = {"model_version": "test-v0", "offset_days": -13.3333, "interval_half_width_days": 3.67}
TODAY = date(2026, 11, 27)


def call(**kw):
    payload = {"user_id": "u1", "last_period_date": "2026-11-10", "previous_cycle_lengths": [28, 28, 28]}
    payload.update(kw)
    return svc.predict_ovulation(payload, artefact=ART, today=TODAY)


def codes(r):
    return [w["code"] for w in r["warnings"]]


def test_regular_three_cycles_success():
    r = call()
    assert r["status"] == "success" and r["data_quality"] == "sufficient"
    assert r["result"]["estimated_ovulation_day"] == 15          # 28 - 13.33 = 14.67 -> 15
    assert r["result"]["estimated_ovulation_date"] == "2026-11-24"  # day 1 = Nov 10
    assert r["result"]["range_start_day"] < 15 < r["result"]["range_end_day"]
    assert r["result"]["confidence_label"] == "moderate"
    assert "ESTIMATE_ONLY" in codes(r)
    assert r["result"]["model_version"] == "test-v0"


def test_no_history_gives_no_date():
    r = call(previous_cycle_lengths=[])
    assert r["status"] == "insufficient_data" and r["data_quality"] == "insufficient"
    assert r["result"]["estimated_ovulation_day"] is None
    assert r["result"]["estimated_ovulation_date"] is None
    assert "previous_cycle_lengths" in r["result"]["missing_inputs"]


def test_one_cycle_is_limited_and_low_confidence():
    r = call(previous_cycle_lengths=[30])
    assert r["status"] == "success" and r["data_quality"] == "limited"
    assert r["result"]["confidence_label"] == "low" and "LIMITED_HISTORY" in codes(r)


def test_uses_only_last_three_lengths():
    assert call(previous_cycle_lengths=[40, 28, 28, 28])["result"]["estimated_ovulation_day"] == 15


def test_high_variation_lowers_confidence():
    r = call(previous_cycle_lengths=[24, 33, 26])
    assert r["result"]["confidence_label"] == "low" and "HIGH_CYCLE_VARIATION" in codes(r)


def test_implausible_lengths_are_ignored_with_warning():
    r = call(previous_cycle_lengths=[5, 28, 28, 28])
    assert "IMPLAUSIBLE_LENGTH_IGNORED" in codes(r) and r["result"]["estimated_ovulation_day"] == 15
    r = call(previous_cycle_lengths=[5, 200])
    assert r["status"] == "insufficient_data"


def test_length_outside_training_range_lowers_confidence():
    r = call(previous_cycle_lengths=[55, 55, 55])
    assert "OUTSIDE_TRAINING_RANGE" in codes(r) and r["result"]["confidence_label"] == "low"


def test_confirmed_pcos_adds_limitation_but_changes_nothing_else():
    base, pcos = call(), call(pcos_diagnosis_status="confirmed")
    assert "PCOS_NOT_MODELLED" in codes(pcos)
    assert pcos["result"]["estimated_ovulation_day"] == base["result"]["estimated_ovulation_day"]
    assert base["result"]["confidence_label"] == "moderate" and pcos["result"]["confidence_label"] == "low"


def test_future_period_date_is_error():
    r = call(last_period_date="2026-12-31")
    assert r["status"] == "error" and "FUTURE_PERIOD_DATE" in codes(r)


@pytest.mark.parametrize("bad", [
    {"last_period_date": "not-a-date"},
    {"previous_cycle_lengths": "28,28"},
    {"previous_cycle_lengths": [28, "abc"]},
    {"pcos_diagnosis_status": "maybe"},
    {"user_id": ""},
])
def test_bad_input_returns_error_envelope_not_exception(bad):
    r = call(**bad)
    assert r["status"] == "error" and "INVALID_INPUT" in codes(r)
    assert r["result"]["estimated_ovulation_date"] is None


def test_missing_required_field_is_error():
    r = svc.predict_ovulation({"user_id": "u1"}, artefact=ART, today=TODAY)
    assert r["status"] == "error"


def test_envelope_shape_and_no_forbidden_claims():
    r = call()
    for k in ["user_id", "feature", "status", "data_quality", "result", "warnings", "generated_at", "version"]:
        assert k in r
    text = json.dumps(r).lower()
    assert "diagnos" not in text.replace("pcos_not_modelled", "")  # no diagnosis claims
    assert "fertile_window" not in text                           # open product decision, not output


def test_real_artefact_loads_if_present():
    p = svc.DEFAULT_ARTEFACT
    if not p.exists():
        pytest.skip("artefact not present")
    a = svc.load_artefact(p)
    assert a["approach"] == "calendar_offset" and -20 < a["offset_days"] < -5


# ---------------- paused states, regularity and reliability (added in step 8b) ----------
PAUSED = ["active_pregnancy", "loss_confirmed", "postpartum"]


@pytest.mark.parametrize("state", PAUSED)
def test_paused_states_return_no_estimate_and_neutral_text(state):
    r = call(reproductive_state=state)
    assert r["status"] == "paused" and r["data_quality"] == "not_applicable"
    assert r["result"]["estimated_ovulation_day"] is None and r["result"]["estimated_ovulation_date"] is None
    assert r["result"]["range_start_day"] is None
    assert codes(r) == ["PAUSED"]
    text = json.dumps(r).lower()
    for word in ["loss", "pregnan", "postpartum", "miscarriage"]:
        assert word not in text          # the reason must never be exposed


@pytest.mark.parametrize("state", PAUSED)
def test_paused_takes_precedence_over_other_checks(state):
    r = call(reproductive_state=state, last_period_date="2026-12-31", previous_cycle_lengths=[])
    assert r["status"] == "paused"


@pytest.mark.parametrize("state", [None, "cycle_tracking", "unknown"])
def test_default_and_unknown_state_still_estimate(state):
    kw = {} if state is None else {"reproductive_state": state}
    assert call(**kw)["status"] == "success"


def test_invalid_state_is_error():
    assert call(reproductive_state="expecting")["status"] == "error"


def test_irregular_cycles_cap_confidence():
    r = call(cycle_regularity="irregular")
    assert r["result"]["confidence_label"] == "low" and "IRREGULAR_CYCLES_REPORTED" in codes(r)


def test_regular_cycles_do_not_change_confidence():
    assert call(cycle_regularity="regular")["result"]["confidence_label"] == "moderate"


@pytest.mark.parametrize("kw", [{"cycle_regularity": "insufficient_history"}, {"menstrual_history_reliable": False}])
def test_unreliable_menstrual_history_caps_confidence(kw):
    r = call(**kw)
    assert r["result"]["confidence_label"] == "low" and "MENSTRUAL_HISTORY_UNRELIABLE" in codes(r)


def test_menstrual_history_reliable_true_changes_nothing():
    assert call(menstrual_history_reliable=True)["result"]["confidence_label"] == "moderate"


def test_invalid_regularity_value_is_error():
    assert call(cycle_regularity="sometimes")["status"] == "error"


def test_generic_paused_state_pauses():
    r = call(reproductive_state="paused")
    assert r["status"] == "paused" and r["result"]["estimated_ovulation_day"] is None
    assert codes(r) == ["PAUSED"]
