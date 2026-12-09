"""
HER360 Menstrual: inference service (v1)

Pure Python, no web framework: the API route calls analyse_cycles(). Combines
  1. the next-period range from cycle_predictor.py (refuses when history is short or erratic), and
  2. FIGO cycle regularity from cycle_regularity.py,
and returns the shared response envelope (same shape as Fertility's).

Rules:
  - Paused states (pregnancy, postpartum, confirmed loss, generic pause): no cycle output at all,
    and the reason is never returned.
  - Never a single date: a range, or a refusal with a reason.
  - No period for more than 90 days triggers a consultation prompt (PROJECT convention, to review).
"""
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

_ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "integration" / "menstrual").exists())
sys.path.insert(0, str(_ROOT / "integration" / "menstrual"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from pydantic import ValidationError
from menstrual_schemas import Envelope, MenstrualRequest, MenstrualResult, Warning_
from cycle_predictor import load_model, predict_next_cycle
from cycle_regularity import assess_pcos_cycle_pattern, assess_regularity

MODEL_VERSION = "menstrual_recency_v2_window12"
PAUSED_STATES = {"active_pregnancy", "loss_confirmed", "postpartum", "paused"}   # same set as Fertility
VALID_MIN_LEN, VALID_MAX_LEN = 10, 180      # gaps outside this are treated as logging errors
NO_PERIOD_ALERT_DAYS = 90
IST = timezone(timedelta(hours=5, minutes=30))

FLAG_MESSAGES = {
    "variation_above_figo": "Your cycle lengths vary more than the usual range for your age.",
    "frequent": "Your cycles are usually shorter than 24 days.",
    "infrequent": "Your cycles are usually longer than 38 days.",
    "some_cycles_short": "At least one recent cycle was shorter than 24 days.",
    "some_cycles_long": "At least one recent cycle was longer than 38 days.",
    "adolescent_norms_unvalidated": "Cycles are often irregular in the first years after periods start; "
                                    "this check uses adult guidance.",
    "age_unknown_lenient_threshold": "Adding your age makes the regularity check more accurate.",
}


def _now():
    return datetime.now(IST).isoformat(timespec="seconds")


def _envelope(status, quality, result=None, warnings=None, user_id=None):
    return Envelope(user_id=user_id, status=status, data_quality=quality, result=result or MenstrualResult(),
                    warnings=warnings or [], generated_at=_now()).model_dump(mode="json")


def analyse_cycles(payload, model=None, today=None):
    """payload: dict matching MenstrualRequest. Returns the envelope as a dict."""
    model = model or load_model()
    today = today or date.today()

    try:
        req = MenstrualRequest.model_validate(payload)
    except ValidationError as e:
        fields = sorted({".".join(str(x) for x in err["loc"]) for err in e.errors()})
        return _envelope("error", "insufficient", user_id=(payload or {}).get("user_id") if isinstance(payload, dict) else None,
                         warnings=[Warning_(code="INVALID_INPUT", message="Input could not be read. Check: " + ", ".join(fields))])

    if req.reproductive_state in PAUSED_STATES:
        return _envelope("paused", "not_applicable", user_id=req.user_id,
                         result=MenstrualResult(model_version=MODEL_VERSION),
                         warnings=[Warning_(code="PAUSED", message="Cycle-based insights are paused.")])

    dates = sorted(set(req.period_start_dates))
    if dates and dates[-1] > today:
        return _envelope("error", "insufficient", user_id=req.user_id,
                         warnings=[Warning_(code="FUTURE_PERIOD_DATE", message="A period date is in the future.")])

    warnings = []
    gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
    lengths = [g for g in gaps if VALID_MIN_LEN <= g <= VALID_MAX_LEN]
    if len(lengths) < len(gaps):
        warnings.append(Warning_(code="IMPLAUSIBLE_LENGTH_IGNORED",
                                 message=f"{len(gaps) - len(lengths)} gap(s) between logged periods looked like logging errors and were ignored."))
    last = dates[-1] if dates else None
    since = (today - last).days if last else None

    reg = assess_regularity(lengths, req.age)
    years_since_first = (req.age - req.age_at_first_period) if (req.age and req.age_at_first_period) else None
    pcos_pattern = assess_pcos_cycle_pattern(lengths, years_since_first)["pattern"]
    for f in reg["flags"]:
        warnings.append(Warning_(code=f.upper(), message=FLAG_MESSAGES[f]))
    if since is not None and since > NO_PERIOD_ALERT_DAYS:
        warnings.append(Warning_(code="NO_PERIOD_90_DAYS",
                                 message="It has been more than 90 days since your last logged period. "
                                         "If you have not had a period, consider talking to a doctor."))

    pred = predict_next_cycle(lengths, last_period_start=last, model=model) if lengths else None
    reliable = bool(pred) and not pred["abstain"]
    result = MenstrualResult(
        cycle_regularity=reg["cycle_regularity"], regularity_flags=reg["flags"], pcos_cycle_pattern=pcos_pattern,
        menstrual_history_reliable=reliable, last_period_date=last, previous_cycle_lengths=lengths,
        days_since_last_period=since, model_version=MODEL_VERSION)

    if not reliable:
        reason = pred["reason"] if pred else "Log at least 2 periods so we can measure a cycle."
        warnings.append(Warning_(code="NO_RELIABLE_ESTIMATE", message=reason))
        status = "insufficient_data"
        quality = "insufficient" if len(lengths) < model["min_cycles"] else "limited"
        return _envelope(status, quality, result=result, warnings=warnings, user_id=req.user_id)

    result.predicted_cycle_length_days = pred["predicted_cycle_length_days"]
    result.range_low_days, result.range_high_days = pred["range_low_days"], pred["range_high_days"]
    result.next_start_low = date.fromisoformat(pred["next_start_low"])
    result.next_start_high = date.fromisoformat(pred["next_start_high"])
    if today > result.next_start_high:
        warnings.append(Warning_(code="LATER_THAN_EXPECTED_RANGE",
                                 message="Your next period is later than the expected range. Log it when it starts."))
    # the range is tested to hold the real date about 90% of the time; fewer cycles -> say so
    result.confidence_label = "moderate" if len(lengths) >= 6 else "low"
    if len(lengths) < 6:
        warnings.append(Warning_(code="LIMITED_HISTORY", message="Estimates get more reliable after 6 logged cycles."))
    warnings.append(Warning_(code="ESTIMATE_ONLY", message="This is an estimate range, not a guarantee."))
    quality = "sufficient" if len(lengths) >= 6 else "limited"
    return _envelope("success", quality, result=result, warnings=warnings, user_id=req.user_id)
