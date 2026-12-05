import pathlib
import sys
from datetime import date, timedelta

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "menstrual"))
sys.path.insert(0, str(ROOT / "integration" / "menstrual"))

from cycle_regularity import assess_pcos_cycle_pattern, assess_regularity, figo_variation_limit
from menstrual_coordinator_adapter import to_coordinator_format, to_fertility_inputs, to_pcos_inputs
from menstrual_service import analyse_cycles

TODAY = date(2026, 12, 5)


def log(lengths, last=date(2026, 11, 20)):
    """Period start dates ending at `last`, built backwards from cycle lengths (oldest first)."""
    dates = [last]
    for n in reversed(lengths):
        dates.insert(0, dates[0] - timedelta(days=n))
    return [d.isoformat() for d in dates]


# --- FIGO regularity -------------------------------------------------------------------------------------
def test_figo_age_bands():
    assert figo_variation_limit(22) == 7 and figo_variation_limit(43) == 7
    assert figo_variation_limit(30) == 9
    assert figo_variation_limit(None) == 9


def test_variation_threshold_depends_on_age():
    lengths = [26, 30, 34]                      # variation 8 days
    assert assess_regularity(lengths, age=22)["cycle_regularity"] == "irregular"
    assert assess_regularity(lengths, age=30)["cycle_regularity"] == "regular"


def test_short_but_steady_cycles_are_irregular_by_frequency():
    out = assess_regularity([22, 23, 22, 23], age=30)
    assert out["cycle_regularity"] == "irregular" and "frequent" in out["flags"]


def test_needs_three_cycles():
    assert assess_regularity([28, 29], age=30)["cycle_regularity"] == "insufficient_history"


# --- service ---------------------------------------------------------------------------------------------
def test_regular_user_gets_a_range_not_a_date():
    out = analyse_cycles(dict(user_id="u1", age=24, period_start_dates=log([28, 29, 27, 30, 28, 29, 28])), today=TODAY)
    r = out["result"]
    assert out["status"] == "success" and r["cycle_regularity"] == "regular"
    assert r["next_start_low"] < r["next_start_high"]
    assert r["menstrual_history_reliable"] is True and r["confidence_label"] == "moderate"


def test_erratic_history_refuses_and_is_irregular():
    out = analyse_cycles(dict(user_id="u2", age=24, period_start_dates=log([25, 35, 27, 41, 30])), today=TODAY)
    assert out["status"] == "insufficient_data"
    assert out["result"]["menstrual_history_reliable"] is False
    assert out["result"]["cycle_regularity"] == "irregular"
    assert out["result"]["next_start_low"] is None


@pytest.mark.parametrize("state", ["active_pregnancy", "postpartum", "loss_confirmed", "paused"])
def test_paused_states_return_nothing_and_no_reason(state):
    out = analyse_cycles(dict(user_id="u3", reproductive_state=state, period_start_dates=log([28, 28, 28])), today=TODAY)
    assert out["status"] == "paused"
    assert out["result"]["cycle_regularity"] is None and out["result"]["previous_cycle_lengths"] == []
    text = str(out).lower()
    assert "pregnan" not in text and "postpartum" not in text and "loss" not in text


def test_no_period_for_90_days_prompts_consultation():
    out = analyse_cycles(dict(user_id="u4", age=30, period_start_dates=log([28, 29, 28], last=date(2026, 8, 1))), today=TODAY)
    assert "NO_PERIOD_90_DAYS" in [w["code"] for w in out["warnings"]]


def test_future_date_is_an_error():
    out = analyse_cycles(dict(user_id="u5", period_start_dates=["2027-01-01"]), today=TODAY)
    assert out["status"] == "error"


def test_bad_input_is_an_error_not_a_crash():
    out = analyse_cycles(dict(user_id="", period_start_dates="not a list"), today=TODAY)
    assert out["status"] == "error"


# --- adapters --------------------------------------------------------------------------------------------
def test_coordinator_format_and_handoffs():
    env = analyse_cycles(dict(user_id="u6", age=24, period_start_dates=log([28, 29, 27, 30, 28, 29])), today=TODAY)
    c = to_coordinator_format(env)
    assert c["submodule"] == "Menstrual" and c["assessment"] == "cycle_estimate_available"
    f = to_fertility_inputs(env)
    assert f["previous_cycle_lengths"] == [28, 29, 27, 30, 28, 29]          # most recent last
    assert f["cycle_regularity"] == "regular" and f["menstrual_history_reliable"] is True
    assert to_pcos_inputs(env) == {"logged_cycle_pattern": "regular"}


def test_paused_handoff_passes_only_the_state():
    env = analyse_cycles(dict(user_id="u7", reproductive_state="postpartum", period_start_dates=log([28, 28, 28])), today=TODAY)
    assert to_fertility_inputs(env) == {"reproductive_state": "paused"}
    assert to_coordinator_format(env)["details"] == {}


def test_fertility_contract_accepts_menstrual_output():
    fert = ROOT / "integration" / "fertility"
    if not (fert / "ovulation_schemas.py").exists():
        pytest.skip("Fertility schemas not in this checkout")
    sys.path.insert(0, str(fert))
    from ovulation_schemas import OvulationRequest
    env = analyse_cycles(dict(user_id="u8", age=24, period_start_dates=log([28, 29, 27, 30])), today=TODAY)
    req = OvulationRequest.model_validate({"user_id": "u8", **to_fertility_inputs(env)})
    assert req.cycle_regularity == "regular"


# --- PCOS-guideline cycle pattern (different from FIGO on purpose) -----------------------------------------
def test_pcos_pattern_differs_from_figo():
    lengths = [26, 30, 34]                                   # FIGO-irregular at 22, normal for PCOS purposes
    assert assess_regularity(lengths, age=22)["cycle_regularity"] == "irregular"
    assert assess_pcos_cycle_pattern(lengths)["pattern"] == "regular"


def test_pcos_pattern_teen_rules():
    assert assess_pcos_cycle_pattern([40, 42, 41], years_since_first_period=0.5)["pattern"] == "not_assessable_first_year"
    assert assess_pcos_cycle_pattern([40, 42, 41], years_since_first_period=2)["pattern"] == "regular"     # <= 45 allowed
    assert assess_pcos_cycle_pattern([40, 42, 41], years_since_first_period=5)["pattern"] == "irregular"   # > 35
