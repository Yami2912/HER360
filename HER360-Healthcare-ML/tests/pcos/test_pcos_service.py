import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "pcos"))
sys.path.insert(0, str(ROOT / "integration" / "pcos"))

from pcos_coordinator_adapter import to_coordinator_format
from pcos_service import screen_pcos

ALL_YES = dict(irregular_cycles=True, weight_gain=True, excess_hair_growth=True, skin_darkening=True, pimples=True)
ALL_NO = {k: False for k in ALL_YES}


def test_model_file_is_the_6_question_version_with_sensible_directions():
    m = json.loads((ROOT / "models" / "pcos" / "pcos_model.json").read_text())
    assert m["features"] == ["age", "irregular_cycles", "weight_gain", "excess_hair_growth", "skin_darkening", "pimples"]
    weights = dict(zip(m["features"], m["coef"]))
    assert all(weights[s] > 0 for s in ALL_YES)          # every symptom raises risk


def test_many_symptoms_give_higher_band_and_doctor_prompt():
    out = screen_pcos(dict(user_id="p1", age=24, **ALL_YES))
    assert out["status"] == "success" and out["result"]["risk_band"] == "higher"
    assert out["result"]["suggest_doctor"] is True


def test_no_symptoms_give_low_band():
    out = screen_pcos(dict(user_id="p2", age=35, **ALL_NO))
    assert out["result"]["risk_band"] == "low"


def test_probability_is_never_returned():
    out = screen_pcos(dict(user_id="p3", age=24, **ALL_YES))
    assert "score" not in out["result"] and "probability" not in json.dumps(out)


def test_each_symptom_never_lowers_risk():
    order = {"low": 0, "moderate": 1, "higher": 2}
    for s in ALL_YES:
        base = screen_pcos(dict(user_id="p4", age=28, **ALL_NO))["result"]["risk_band"]
        with_s = screen_pcos(dict(user_id="p4", age=28, **{**ALL_NO, s: True}))["result"]["risk_band"]
        assert order[with_s] >= order[base]


def test_cycle_log_overrides_self_report_and_says_so():
    out = screen_pcos(dict(user_id="p5", age=24, **{**ALL_NO, "irregular_cycles": False}, logged_cycle_pattern="irregular"))
    codes = [w["code"] for w in out["warnings"]]
    assert out["result"]["irregular_cycles_source"] == "cycle_log"
    assert "LOG_AND_ANSWER_DISAGREE" in codes


def test_insufficient_history_falls_back_to_self_report():
    out = screen_pcos(dict(user_id="p6", age=24, **ALL_NO, logged_cycle_pattern="insufficient_history"))
    assert out["result"]["irregular_cycles_source"] == "self_report"


def test_too_few_answers_gives_no_band_when_band_is_still_open():
    # two "no" answers: the other three could still move her from low to higher, so no band yet
    out = screen_pcos(dict(user_id="p7", age=30, pimples=False, weight_gain=False))
    assert out["status"] == "insufficient_data" and out["result"]["risk_band"] is None
    assert out["result"]["possible_bands"][0] == "low" and "BAND_NOT_SETTLED" in [w["code"] for w in out["warnings"]]


def test_skipped_questions_never_understate_the_band():
    """The review's Weakness 1: for every pattern of answered/skipped questions, a band is given only if
    every possible completion of the skipped questions gives that same band."""
    import itertools
    sys.path.insert(0, str(ROOT / "models" / "pcos"))
    from pcos_adaptive import _band, _score
    m = json.loads((ROOT / "models" / "pcos" / "pcos_model.json").read_text())
    syms = list(ALL_YES)
    for age in (17, 22, 30, 39):
        for pattern in itertools.product([None, 0, 1], repeat=5):
            answers = dict(zip(syms, pattern))
            out = screen_pcos(dict(user_id="w1", age=age, **{k: (None if v is None else bool(v)) for k, v in answers.items()}))
            free = [s for s in syms if answers[s] is None]
            completions = {_band(m, _score(m, {**{s: answers[s] or 0 for s in syms}, **dict(zip(free, c)), "age": age}))
                           for c in itertools.product([0, 1], repeat=len(free))}
            if out["status"] == "success":
                assert completions == {out["result"]["risk_band"]}
            else:
                assert len(completions) > 1


@pytest.mark.parametrize("state", ["active_pregnancy", "postpartum", "loss_confirmed", "paused"])
def test_paused_states_do_not_screen(state):
    out = screen_pcos(dict(user_id="p8", age=24, reproductive_state=state, **ALL_YES))
    assert out["status"] == "paused" and out["result"]["risk_band"] is None


def test_teen_user_gets_a_warning():
    out = screen_pcos(dict(user_id="p9", age=17, **ALL_NO))
    assert "AGE_OUTSIDE_TRAINING" in [w["code"] for w in out["warnings"]]


def test_coordinator_format_keeps_risk_and_confidence_apart():
    c = to_coordinator_format(screen_pcos(dict(user_id="p10", age=24, **ALL_YES)))
    assert c["submodule"] == "PCOS" and c["assessment"] == "elevated_screening_risk"
    assert c["risk_band"] == "higher" and c["confidence_label"] == "moderate"
    assert c["recommendations"] == ["seek_professional_evaluation_pcos"]


def test_first_year_after_periods_leaves_cycle_question_out():
    out = screen_pcos(dict(user_id="p11", age=13, irregular_cycles=True, weight_gain=False, excess_hair_growth=False,
                           skin_darkening=False, pimples=True, logged_cycle_pattern="not_assessable_first_year"))
    assert "FIRST_YEAR_CYCLES_NORMAL" in [w["code"] for w in out["warnings"]]
    assert "irregular_cycles" in out["result"]["unanswered"]
