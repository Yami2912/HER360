import pathlib
import sys
from datetime import date

ROOT = next(
    p for p in pathlib.Path(__file__).resolve().parents
    if (p / "models" / "fertility" / "ovulation_predictor").exists()
)
sys.path.insert(0, str(ROOT / "models" / "fertility" / "ovulation_predictor"))
sys.path.insert(0, str(ROOT / "integration" / "fertility"))

from ovulation_service_v2 import predict_ovulation_v2
from ovulation_coordinator_adapter_v2 import to_coordinator_format_v2


def test_v2_regular_cycle_moderate_confidence():
    env = predict_ovulation_v2(
        {
            "user_id": "u_reg",
            "last_period_date": date(2026, 11, 1),
            "previous_cycle_lengths": [28, 29, 28],
        },
        today=date(2026, 11, 15),
    )
    assert env["status"] == "success"
    assert env["result"]["confidence_label"] == "moderate"
    assert env["result"]["window_widened"] is False
    assert env["result"]["estimated_ovulation_day"] == 15


def test_v2_abstains_on_high_variation_without_signals():
    env = predict_ovulation_v2(
        {
            "user_id": "u_abs",
            "last_period_date": date(2026, 11, 1),
            "previous_cycle_lengths": [26, 38, 29],
            "cycle_regularity": "irregular",
        },
        today=date(2026, 11, 15),
    )
    assert env["status"] == "abstained"
    assert env["result"]["estimated_ovulation_day"] is None
    assert env["result"]["estimated_ovulation_date"] is None
    assert env["result"]["cycle_type_used"] == "abstained_high_uncertainty"

    coord = to_coordinator_format_v2(env)
    assert coord["assessment"] == "ovulation_prediction_abstained"
    assert coord["confidence_label"] is None
    assert "estimated_ovulation_day" not in coord["details"]


def test_v2_widens_window_when_biomarker_signal_present():
    reg = predict_ovulation_v2(
        {
            "user_id": "u_ref",
            "last_period_date": date(2026, 11, 1),
            "previous_cycle_lengths": [28, 29, 28],
        },
        today=date(2026, 11, 15),
    )
    widened = predict_ovulation_v2(
        {
            "user_id": "u_sig",
            "last_period_date": date(2026, 11, 1),
            "previous_cycle_lengths": [26, 38, 29],
            "cycle_regularity": "irregular",
            "lh_surge_positive": True,
        },
        today=date(2026, 11, 15),
    )
    assert widened["status"] == "success"
    assert widened["result"]["window_widened"] is True
    assert widened["result"]["confidence_label"] == "low"
    assert widened["result"]["signals_used"] == ["lh_surge_positive"]

    reg_span = reg["result"]["range_end_day"] - reg["result"]["range_start_day"]
    wide_span = widened["result"]["range_end_day"] - widened["result"]["range_start_day"]
    assert wide_span > reg_span


def test_v2_post_ovulation_bbt_only_widens_further_and_warns():
    lh_env = predict_ovulation_v2(
        {
            "user_id": "u_lh",
            "last_period_date": date(2026, 11, 1),
            "previous_cycle_lengths": [26, 38, 29],
            "cycle_regularity": "irregular",
            "lh_surge_positive": True,
        },
        today=date(2026, 11, 15),
    )
    bbt_env = predict_ovulation_v2(
        {
            "user_id": "u_bbt",
            "last_period_date": date(2026, 11, 1),
            "previous_cycle_lengths": [26, 38, 29],
            "cycle_regularity": "irregular",
            "bbt_rise_detected": True,
        },
        today=date(2026, 11, 15),
    )
    codes = [w["code"] for w in bbt_env["warnings"]]
    assert "POST_OVULATION_BBT_ONLY" in codes
    assert bbt_env["result"]["window_widened"] is True

    lh_span = lh_env["result"]["range_end_day"] - lh_env["result"]["range_start_day"]
    bbt_span = bbt_env["result"]["range_end_day"] - bbt_env["result"]["range_start_day"]
    assert bbt_span >= lh_span


def _signs(today=date(2026, 11, 20), **kw):
    p = {"user_id": "u_s", "last_period_date": date(2026, 11, 1), "previous_cycle_lengths": [52, 31, 41],
         "cycle_regularity": "irregular", "pcos_diagnosis_status": "confirmed", **kw}
    return predict_ovulation_v2(p, today=today)


def test_v2_dated_lh_test_sets_the_window_not_the_calendar():
    env = _signs(lh_surge_date=date(2026, 11, 20))
    r = env["result"]
    assert env["status"] == "success" and r["cycle_type_used"] == "observed_signs"
    assert (r["range_start_date"], r["estimated_ovulation_date"], r["range_end_date"]) == ("2026-11-20", "2026-11-21", "2026-11-22")
    assert r["confidence_label"] == "low" and r["window_passed"] is False                 # PCOS: tests are less reliable
    assert "PCOS_SIGNS_LESS_RELIABLE" in [w["code"] for w in env["warnings"]]
    assert to_coordinator_format_v2(env)["contributing_factors"] == ["lh_surge_positive"]


def test_v2_temperature_rise_never_gives_a_future_window():
    r = _signs(bbt_rise_date=date(2026, 11, 20))["result"]
    assert r["range_end_date"] == "2026-11-20" and r["estimated_ovulation_date"] == "2026-11-19"


def test_v2_works_with_no_cycle_history_and_regular_users_get_moderate():
    env = _signs(previous_cycle_lengths=[], cycle_regularity="insufficient_history", pcos_diagnosis_status="unknown",
                 lh_surge_date=date(2026, 11, 14))
    assert env["status"] == "success" and env["data_quality"] == "limited"
    assert env["result"]["confidence_label"] == "moderate" and env["result"]["window_passed"] is True


def test_v2_ignores_signs_from_an_earlier_cycle_or_the_future():
    for d in (date(2026, 10, 20), date(2026, 11, 25)):
        assert _signs(lh_surge_date=d)["status"] == "abstained"


def test_v2_signs_that_disagree_are_flagged():
    env = _signs(pcos_diagnosis_status="unknown", lh_surge_date=date(2026, 11, 18), bbt_rise_date=date(2026, 11, 10))
    assert env["result"]["confidence_label"] == "low" and "SIGNS_DISAGREE" in [w["code"] for w in env["warnings"]]
    ok = _signs(pcos_diagnosis_status="unknown", lh_surge_date=date(2026, 11, 14), bbt_rise_date=date(2026, 11, 17))
    assert ok["result"]["confidence_label"] == "moderate" and len(ok["result"]["signals_used"]) == 2


def test_v2_signs_do_not_override_a_paused_state():
    assert _signs(reproductive_state="active_pregnancy", lh_surge_date=date(2026, 11, 20))["status"] == "paused"
