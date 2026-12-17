import pathlib
import sys
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "menstrual"))
sys.path.insert(0, str(ROOT / "integration" / "menstrual"))

from menstrual_guidance import build_guidance
from menstrual_schemas import SymptomDay
from symptom_analysis import analyse_symptoms


def cycles(n, length=28, start=date(2026, 1, 1)):
    return [start + timedelta(days=length * i) for i in range(n + 1)]


def daily(starts, pain_per_period=None, low_mood_before=False, flow_days=5):
    out = []
    for i, (s, nxt) in enumerate(zip(starts, starts[1:])):
        for k in range((nxt - s).days):
            d = s + timedelta(days=k)
            sym = ["low_mood"] if (low_mood_before and d >= nxt - timedelta(days=7)) else []
            out.append(dict(day=d, flow="medium" if k < flow_days else "none",
                            pain=(pain_per_period[i] if pain_per_period and k < 3 else 0), symptoms=sym))
    return out


def test_worsening_pain_is_found_and_triggers_doctor_message():
    starts = cycles(6)
    out = analyse_symptoms(starts, daily(starts, pain_per_period=[2, 3, 4, 5, 6, 8]))
    assert out["pain_trend"] == "worsening"
    env = {"status": "success", "result": {"regularity_flags": []}, "warnings": []}
    assert build_guidance(env, age=24, symptom_summary=out)["items"][0]["key"] == "pain_worsening_doctor"


def test_steady_pain_is_stable_without_warnings():
    starts = cycles(6)
    out = analyse_symptoms(starts, daily(starts, pain_per_period=[4] * 6))
    assert out["pain_trend"] == "stable" and out["typical_period_pain"] == "moderate"


def test_premenstrual_low_mood_is_cyclical():
    starts = cycles(3)
    out = analyse_symptoms(starts, daily(starts, low_mood_before=True))
    assert [s["symptom"] for s in out["cyclical_symptoms"]] == ["low_mood"]


def test_prolonged_bleeding_counts_periods_over_8_days():
    starts = cycles(2)
    assert analyse_symptoms(starts, daily(starts, flow_days=10))["prolonged_bleeding_periods"] == 2


def test_lifestyle_needs_9_cycles():
    starts = cycles(5)
    assert "lifestyle_needs_9_cycles" in analyse_symptoms(starts, daily(starts))["notes"]


def test_empty_log_is_handled():
    assert "not_enough_log" in analyse_symptoms([], [])["notes"]


def test_symptom_day_contract_accepts_a_full_day():
    SymptomDay(day=date(2026, 1, 1), flow="light", pain=5, symptoms=["cramps", "low_mood"],
               sleep_hours=7.5, stress=4, exercise_minutes=30)
