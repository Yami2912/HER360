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
