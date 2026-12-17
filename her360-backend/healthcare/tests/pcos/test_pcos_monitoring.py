import pathlib
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "pcos"))

from pcos_monitoring import track

NO = dict(irregular_cycles=False, weight_gain=False, excess_hair_growth=False, skin_darkening=False, pimples=False)
TODAY = date(2026, 12, 5)


def test_no_history():
    assert track([], today=TODAY)["alerts"] == ["no_screen_yet"]


def test_band_increase_and_new_hair_growth_alert():
    h = [dict(screened_on=date(2026, 3, 1), answers=NO, risk_band="low"),
         dict(screened_on=date(2026, 9, 1), answers={**NO, "excess_hair_growth": True, "pimples": True}, risk_band="moderate")]
    out = track(h, today=TODAY)
    assert out["band_change"] == "up" and out["new_symptoms"] == ["excess_hair_growth", "pimples"]
    assert "new_hair_growth_see_doctor" in out["alerts"] and "band_increased" in out["alerts"]


def test_rescreen_due_and_stale():
    out = track([dict(screened_on=date(2025, 10, 1), answers=NO, risk_band="low")], today=TODAY)
    assert out["rescreen_due"] and out["latest_is_stale"]


def test_order_of_history_does_not_matter():
    h = [dict(screened_on=date(2026, 9, 1), answers=NO, risk_band="low"),
         dict(screened_on=date(2026, 3, 1), answers=NO, risk_band="higher")]
    assert track(h, today=TODAY)["band_change"] == "down"


def test_unanswered_is_not_a_new_symptom():
    h = [dict(screened_on=date(2026, 3, 1), answers={**NO, "pimples": None}, risk_band="low"),
         dict(screened_on=date(2026, 9, 1), answers={**NO, "pimples": True}, risk_band="low")]
    assert track(h, today=TODAY)["new_symptoms"] == []
