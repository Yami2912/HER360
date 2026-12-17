"""
HER360 PCOS: three-feature summary (v1). Rules only.

Combines what HER360 already knows into the three features the 2023 International PCOS Guideline uses
(Teede et al. 2023, doi:10.1093/humrep/dead156):
  1. Ovulatory dysfunction  <- Menstrual module's pcos_cycle_pattern (guideline cycle rule), else self-report
  2. Clinical hyperandrogenism <- PCOS questionnaire: excess hair growth = present; pimples alone = possible
     (the guideline counts severe acne; the app does not grade severity)
  3. Polycystic ovarian morphology <- ultrasound module (not used within 8 years of the first period)

Adults: two of three features -> "pattern_met". Within 8 years of the first period: ultrasound is not used,
and both irregular cycles and hyperandrogenism are needed. The output is a summary to take to a doctor:
other conditions must be excluded before PCOS can be diagnosed. Never a diagnosis. For clinical review.
"""
from datetime import datetime, timezone

PAUSED = {"active_pregnancy", "loss_confirmed", "postpartum", "paused"}
ASSUMED_AGE_AT_FIRST_PERIOD = 12


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def summarise(user_id, menstrual_envelope=None, pcos_answers=None, ultrasound_envelope=None,
              age=None, age_at_first_period=None, reproductive_state="cycle_tracking"):
    env = dict(user_id=user_id, feature="pcos_summary", generated_at=_now(), version="v1", warnings=[])
    if reproductive_state in PAUSED or any(e and e.get("status") == "paused"
                                            for e in (menstrual_envelope, ultrasound_envelope)):
        return dict(env, status="paused", data_quality="not_applicable", result={})
    answers = pcos_answers or {}

    # 1 ovulatory dysfunction
    pattern = ((menstrual_envelope or {}).get("result") or {}).get("pcos_cycle_pattern")
    if pattern in ("regular", "irregular"):
        ovul, ovul_src = ("present" if pattern == "irregular" else "absent"), "cycle_log"
    elif answers.get("irregular_cycles") is not None:
        ovul, ovul_src = ("present" if answers["irregular_cycles"] else "absent"), "self_report"
    else:
        ovul, ovul_src = "unknown", "missing"
    if pattern == "not_assessable_first_year":
        ovul, ovul_src = "not_assessable", "cycle_log"

    # 2 clinical hyperandrogenism
    hair, acne = answers.get("excess_hair_growth"), answers.get("pimples")
    if hair is True:
        hyper = "present"
    elif acne is True:
        hyper = "possible"
    elif hair is False and acne is False:
        hyper = "absent"
    else:
        hyper = "unknown"

    # 3 ovarian morphology (with the 8-year rule)
    first = age_at_first_period if age_at_first_period is not None else ASSUMED_AGE_AT_FIRST_PERIOD
    young = age is not None and (age - first) < 8
    if young:
        pcom = "not_used"
    else:
        f = ((ultrasound_envelope or {}).get("result") or {}).get("ultrasound_finding")
        pcom = {"pcom_pattern_likely": "present", "pcom_pattern_unlikely": "absent"}.get(f, "unknown")

    features = dict(ovulatory_dysfunction=ovul, hyperandrogenism=hyper, ovarian_morphology=pcom)
    present = [k for k, v in features.items() if v == "present"]
    unknown = [k for k, v in features.items() if v in ("unknown", "possible")]

    if young:
        needed = ("ovulatory_dysfunction", "hyperandrogenism")
        if all(features[k] == "present" for k in needed):
            verdict = "pattern_met"
        elif any(features[k] == "present" for k in needed):
            verdict = "partial_reassess_later"
        else:
            verdict = "pattern_not_met" if not unknown else "incomplete"
    else:
        if len(present) >= 2:
            verdict = "pattern_met"
        elif len(present) + len(unknown) >= 2:
            verdict = "incomplete"
        else:
            verdict = "pattern_not_met"

    messages = {
        "pattern_met": "Your data shows the combination of features that doctors look for in PCOS. "
                       "Only a doctor can diagnose PCOS, after ruling out other conditions. Take this summary to a gynaecologist.",
        "incomplete": "Some features are still unknown. Completing them (cycle log, symptom questions, scan) gives a clearer picture.",
        "partial_reassess_later": "One feature is present. At your stage, guidelines suggest watching and reassessing later; "
                                  "talk to a doctor if symptoms bother you.",
        "pattern_not_met": "Your data does not show the combination of features seen in PCOS."}
    missing = {"ovulatory_dysfunction": "log at least 3 periods or answer the cycle question",
               "hyperandrogenism": "answer the hair growth and pimples questions",
               "ovarian_morphology": "upload a recent ovarian ultrasound (optional)"}
    if young:
        env["warnings"].append(dict(code="ULTRASOUND_NOT_USED_WITHIN_8_YEARS",
                                    message="Within 8 years of the first period (before full reproductive maturity), the 2023 guideline does not use ovarian ultrasound; cycles and symptoms only."))
    if age_at_first_period is None and age is not None:
        env["warnings"].append(dict(code="AGE_AT_FIRST_PERIOD_ASSUMED", message="12 was assumed for the 8-year rule."))
    result = dict(features=features, ovulatory_source=ovul_src, features_present=len(present), verdict=verdict,
                  message=messages[verdict], suggest_doctor=verdict == "pattern_met",
                  to_complete=[missing[k] for k in unknown if k in missing and features[k] == "unknown"])
    quality = "sufficient" if not unknown else ("limited" if present else "insufficient")
    return dict(env, status="success", data_quality=quality, result=result)
