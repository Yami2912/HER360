"""
HER360 PCOS: inference service (v1)

Pure Python: the API route calls screen_pcos(). Wraps pcos_predictor.py (6-question logistic regression)
and returns the shared envelope.

Rules:
  - Screening hint only, never a diagnosis; the probability is never returned, only the band.
  - Paused states: no screening (cycle symptoms are not interpretable in pregnancy or postpartum).
  - When the Menstrual module has judged the cycles with the PCOS-guideline rule (regular / irregular), that
    replaces the user's own answer about irregular periods: the log wins. With 'insufficient_history' the
    user's answer is used. In the first year after the first period, irregular cycles are normal (guideline
    rec 1.1.1), so the question is left out.
  - A band is given only when it is settled: no combination of answers to the unanswered questions
    could change it (see pcos_adaptive.py). Otherwise the result says which bands are still possible and
    which questions would settle it. (Before 5 Dec the unanswered questions were silently treated as "no",
    which reported the lowest possible band; see the code review.)
"""
import pathlib
import sys
from datetime import datetime, timedelta, timezone

_ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "integration" / "pcos").exists())
sys.path.insert(0, str(_ROOT / "integration" / "pcos"))
_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from pydantic import ValidationError
from pcos_schemas import Envelope, PcosRequest, PcosResult, Warning_
from pcos_adaptive import bounds
from pcos_predictor import load_model, predict_pcos_risk

PAUSED_STATES = {"active_pregnancy", "loss_confirmed", "postpartum", "paused"}
SYMPTOMS = ["irregular_cycles", "weight_gain", "excess_hair_growth", "skin_darkening", "pimples"]
BAND_ORDER = ["low", "moderate", "higher"]
IST = timezone(timedelta(hours=5, minutes=30))


def _now():
    return datetime.now(IST).isoformat(timespec="seconds")


def _envelope(status, quality, result=None, warnings=None, user_id=None):
    return Envelope(user_id=user_id, status=status, data_quality=quality, result=result or PcosResult(),
                    warnings=warnings or [], generated_at=_now()).model_dump(mode="json")


def screen_pcos(payload, model=None):
    model = model or load_model(str(_HERE / "pcos_model.json"))
    mv = model.get("model_version")
    try:
        req = PcosRequest.model_validate(payload)
    except ValidationError as e:
        fields = sorted({".".join(str(x) for x in err["loc"]) for err in e.errors()})
        return _envelope("error", "insufficient", user_id=(payload or {}).get("user_id") if isinstance(payload, dict) else None,
                         warnings=[Warning_(code="INVALID_INPUT", message="Input could not be read. Check: " + ", ".join(fields))])

    if req.reproductive_state in PAUSED_STATES:
        return _envelope("paused", "not_applicable", user_id=req.user_id, result=PcosResult(model_version=mv),
                         warnings=[Warning_(code="PAUSED", message="PCOS screening is paused.")])

    warnings = []
    answers = {s: getattr(req, s) for s in SYMPTOMS}

    # the cycle log wins over the self-reported answer
    source = "self_report" if answers["irregular_cycles"] is not None else "missing"
    if req.logged_cycle_pattern == "not_assessable_first_year":
        answers["irregular_cycles"], source = None, "missing"
        warnings.append(Warning_(code="FIRST_YEAR_CYCLES_NORMAL",
                                 message="Irregular periods are normal in the first year after periods start, "
                                         "so that question was left out."))
    elif req.logged_cycle_pattern in ("regular", "irregular"):
        from_log = req.logged_cycle_pattern == "irregular"
        if answers["irregular_cycles"] is not None and answers["irregular_cycles"] != from_log:
            warnings.append(Warning_(code="LOG_AND_ANSWER_DISAGREE",
                                     message="Your period log and your answer about irregular periods differ; "
                                             "we used your period log."))
        answers["irregular_cycles"], source = from_log, "cycle_log"
        warnings.append(Warning_(code="CYCLE_ANSWER_FROM_LOG", message="Irregular periods were judged from your period log."))

    answered = [s for s in SYMPTOMS if answers[s] is not None]
    lo, hi = bounds(model, req.age, answers)
    certain = lo == hi
    if certain and len(answered) < len(SYMPTOMS):
        warnings.append(Warning_(code="BAND_CERTAIN_EARLY",
                                 message="Your answers so far already settle the result, so the other questions were not needed."))
    if not certain:
        possible = BAND_ORDER[BAND_ORDER.index(lo):BAND_ORDER.index(hi) + 1]
        missing = [s for s in SYMPTOMS if answers[s] is None]
        return _envelope("insufficient_data", "insufficient", user_id=req.user_id,
                         result=PcosResult(unanswered=missing, possible_bands=possible,
                                           irregular_cycles_source=source, model_version=mv),
                         warnings=warnings + [Warning_(code="BAND_NOT_SETTLED",
                                                       message=f"With these answers the result could be anywhere from {lo} to {hi}. "
                                                               "Please answer the remaining questions.")])

    if req.age is None:
        warnings.append(Warning_(code="AGE_MISSING", message="Age was not given; a typical age was assumed."))
    elif req.age < model["min_age"]:
        warnings.append(Warning_(code="AGE_OUTSIDE_TRAINING",
                                 message="This screen was built on women aged 20 and over; it is less certain for younger users."))

    inputs = {s: (int(v) if v is not None else None) for s, v in answers.items()}
    inputs["age"] = req.age
    out = predict_pcos_risk(inputs, model)

    complete = (len(answered) == len(SYMPTOMS) or certain) and req.age is not None
    result = PcosResult(
        risk_band=out["risk_band"], main_reasons_raising=out["main_reasons_raising"],
        main_reasons_lowering=out["main_reasons_lowering"], suggest_doctor=out["suggest_doctor"],
        unanswered=out["unanswered"], irregular_cycles_source=source,
        confidence_label="moderate" if complete else "low", model_version=mv)
    warnings.append(Warning_(code="SCREENING_ONLY", message="This is a screening hint, not a diagnosis."))
    return _envelope("success", "sufficient" if complete else "limited", result=result, warnings=warnings, user_id=req.user_id)
