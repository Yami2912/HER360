import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "pcos"))
sys.path.insert(0, str(ROOT / "integration" / "pcos"))

from pcos_management import MESSAGES, build_plan
from pcos_service import screen_pcos

YES = dict(irregular_cycles=True, weight_gain=True, excess_hair_growth=True, skin_darkening=False, pimples=True)
NO = {k: False for k in YES}


def keys(plan):
    return [i["key"] for i in plan["items"]]


def test_higher_band_starts_with_doctor_and_follows_her_reasons():
    plan = build_plan(screen_pcos(dict(user_id="m1", age=24, **YES)), age=24)
    k = keys(plan)
    assert k[0] == "see_doctor_assessment"
    assert {"mention_hair_growth", "mention_cycles", "activity_adult_weight", "weight_respect", "mood_checkin"} <= set(k)


def test_low_band_gets_general_advice_only():
    k = keys(build_plan(screen_pcos(dict(user_id="m2", age=30, **NO)), age=30))
    assert "see_doctor_assessment" not in k and "mood_checkin" not in k
    assert {"activity_adult", "healthy_eating"} <= set(k)


def test_teen_gets_teen_activity_and_context():
    k = keys(build_plan(screen_pcos(dict(user_id="m3", age=16, **YES)), age=16))
    assert "activity_teen" in k and "teen_context" in k and "activity_adult" not in k


def test_no_plan_when_screening_did_not_run():
    plan = build_plan(screen_pcos(dict(user_id="m4", age=24, reproductive_state="postpartum", **YES)))
    assert plan["status"] == "no_plan" and plan["items"] == []


def test_every_message_has_a_source_and_is_marked_for_review():
    plan = build_plan(screen_pcos(dict(user_id="m5", age=24, **YES)), age=24)
    assert all(i["source"] and i["review_status"] == "needs_clinical_review" for i in plan["items"])


def test_no_medicines_or_weight_loss_targets_in_any_message():
    text = " ".join(m[1].lower() for m in MESSAGES.values())
    for banned in ["metformin", "pill", "%", "lose weight", "diagnosed with pcos"]:
        assert banned not in text
