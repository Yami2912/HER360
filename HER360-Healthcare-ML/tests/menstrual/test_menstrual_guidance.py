import pathlib
import sys
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "menstrual"))
sys.path.insert(0, str(ROOT / "integration" / "menstrual"))

from menstrual_guidance import MESSAGES, build_guidance
from menstrual_service import analyse_cycles

TODAY = date(2026, 12, 5)


def log(lengths, last=date(2026, 11, 20)):
    dates = [last]
    for n in reversed(lengths):
        dates.insert(0, dates[0] - timedelta(days=n))
    return [d.isoformat() for d in dates]


def keys(g):
    return [i["key"] for i in g["items"]]


def env(lengths, age, **kw):
    return analyse_cycles(dict(user_id="g", age=age, period_start_dates=log(lengths, **kw)), today=TODAY)


def test_regular_adult_gets_activity_only():
    k = keys(build_guidance(env([28, 29, 27, 30, 28, 29], 24), age=24))
    assert k == ["activity_adult", "less_sitting"]


def test_teen_gets_teen_activity():
    assert "activity_teen" in keys(build_guidance(env([28, 29, 27, 30], 16), age=16))


def test_irregular_adult_gets_explanation_teen_gets_reassurance():
    assert "irregular_explained" in keys(build_guidance(env([25, 35, 27, 41, 30], 24), age=24))
    assert "teen_irregular_normal" in keys(build_guidance(env([25, 35, 27, 41, 30], 16), age=16))


def test_pain_brings_exercise_and_severe_pain_brings_doctor_first():
    g = build_guidance(env([28, 29, 27, 30], 24), age=24, period_pain="severe")
    assert keys(g)[0] == "severe_pain_doctor"
    assert {"exercise_for_period_pain", "gentle_options"} <= set(keys(g))


def test_no_period_90_days_is_first():
    g = build_guidance(env([28, 29, 28], 30, last=date(2026, 8, 1)), age=30)
    assert keys(g)[0] == "no_period_doctor"


def test_paused_gives_no_guidance():
    e = analyse_cycles(dict(user_id="g", reproductive_state="postpartum", period_start_dates=log([28, 28, 28])), today=TODAY)
    assert build_guidance(e)["items"] == []


def test_every_message_has_source_and_review_flag():
    g = build_guidance(env([25, 35, 27, 41, 30], 24), age=24, period_pain="severe")
    assert all(i["source"] and i["review_status"] == "needs_clinical_review" for i in g["items"])
    assert all("ibuprofen" not in m[1].lower() and "pill" not in m[1].lower() for m in MESSAGES.values())
