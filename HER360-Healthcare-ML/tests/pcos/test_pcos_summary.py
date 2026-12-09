import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "pcos"))
from pcos_summary import summarise

M_IRREG = dict(status="success", result=dict(pcos_cycle_pattern="irregular"))
M_REG = dict(status="success", result=dict(pcos_cycle_pattern="regular"))
US_YES = dict(status="success", result=dict(ultrasound_finding="pcom_pattern_likely"))
US_NO = dict(status="success", result=dict(ultrasound_finding="pcom_pattern_unlikely"))


def test_two_of_three_in_adults_is_pattern_met_with_doctor_prompt():
    out = summarise("u", M_IRREG, dict(excess_hair_growth=True, pimples=False), None, age=28, age_at_first_period=12)
    r = out["result"]
    assert r["verdict"] == "pattern_met" and r["suggest_doctor"] and r["features_present"] == 2
    assert "Only a doctor can diagnose" in r["message"]


def test_cycle_log_wins_over_self_report():
    out = summarise("u", M_REG, dict(irregular_cycles=True, excess_hair_growth=True), US_NO, age=28, age_at_first_period=12)
    assert out["result"]["features"]["ovulatory_dysfunction"] == "absent" and out["result"]["ovulatory_source"] == "cycle_log"
    assert out["result"]["verdict"] == "pattern_not_met"


def test_one_feature_with_unknowns_is_incomplete_and_says_what_to_add():
    out = summarise("u", M_IRREG, {}, None, age=28, age_at_first_period=12)
    assert out["result"]["verdict"] == "incomplete"
    assert any("ultrasound" in t for t in out["result"]["to_complete"])


def test_pimples_alone_is_only_possible():
    out = summarise("u", M_REG, dict(excess_hair_growth=False, pimples=True), US_YES, age=28, age_at_first_period=12)
    assert out["result"]["features"]["hyperandrogenism"] == "possible" and out["result"]["verdict"] != "pattern_met"


def test_within_8_years_ultrasound_is_ignored_and_both_other_features_needed():
    out = summarise("u", M_IRREG, dict(excess_hair_growth=False, pimples=False), US_YES, age=18, age_at_first_period=12)
    r = out["result"]
    assert r["features"]["ovarian_morphology"] == "not_used" and r["verdict"] == "partial_reassess_later"
    both = summarise("u", M_IRREG, dict(excess_hair_growth=True), US_NO, age=18, age_at_first_period=12)
    assert both["result"]["verdict"] == "pattern_met"


def test_paused_returns_nothing():
    out = summarise("u", M_IRREG, dict(excess_hair_growth=True), US_YES, age=30, reproductive_state="postpartum")
    assert out["status"] == "paused" and out["result"] == {}
