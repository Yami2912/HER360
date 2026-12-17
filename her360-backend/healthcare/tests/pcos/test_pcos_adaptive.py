import itertools
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "pcos"))
sys.path.insert(0, str(ROOT / "integration" / "pcos"))

from pcos_adaptive import SYMPTOMS, _band, _score, next_question
from pcos_service import screen_pcos

MODEL = json.loads((ROOT / "models" / "pcos" / "pcos_model.json").read_text())


def run_adaptive(age, truth):
    answers = {}
    while True:
        q, band = next_question(MODEL, age, answers)
        if q is None:
            return band, len(answers)
        answers[q] = truth[q]


def test_early_stop_always_matches_the_full_questionnaire():
    """Every one of the 32 answer combinations, at several ages: the adaptive band equals the full band."""
    asked = []
    for age in (16, 22, 30, 38):
        for combo in itertools.product([0, 1], repeat=5):
            truth = dict(zip(SYMPTOMS, combo))
            full = _band(MODEL, _score(MODEL, {**truth, "age": age}))
            band, n = run_adaptive(age, truth)
            assert band == full
            asked.append(n)
    assert sum(asked) / len(asked) < 5          # it does save questions


def test_service_accepts_fewer_answers_when_band_is_certain():
    age, truth = 22, dict(irregular_cycles=1, weight_gain=1, excess_hair_growth=1, skin_darkening=1, pimples=1)
    answers = {}
    while True:
        q, band = next_question(MODEL, age, answers)
        if q is None:
            break
        answers[q] = truth[q]
    out = screen_pcos(dict(user_id="a1", age=age, **{k: bool(v) for k, v in answers.items()}))
    assert out["status"] == "success" and out["result"]["risk_band"] == band
    if len(answers) < 5:
        assert "BAND_CERTAIN_EARLY" in [w["code"] for w in out["warnings"]]
