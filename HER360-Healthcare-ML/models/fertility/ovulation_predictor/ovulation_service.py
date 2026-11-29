"""
HER360 Fertility - Ovulation Predictor: inference service (v1)

Pure Python: no web framework, no training code. The API layer will call predict_ovulation().
Uses the saved artefact ovulation_calendar_v1.json (offset + range width).

Rules:
  - Never invent a date: no valid previous cycle -> status 'insufficient_data'.
  - Output is an estimate with a range, never a certainty, never contraception advice.
"""
import json
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

_ROOT = next(p for p in pathlib.Path(__file__).resolve().parents
             if (p / "integration" / "fertility").exists())
sys.path.insert(0, str(_ROOT / "integration" / "fertility"))

from pydantic import ValidationError
from ovulation_schemas import OvulationRequest, OvulationResult, Envelope, Warning_

DEFAULT_ARTEFACT = pathlib.Path(__file__).resolve().parent / "ovulation_calendar_v1.json"

# Range of cycle lengths present in the training data (18-51 days).
TRAIN_MIN_LEN, TRAIN_MAX_LEN = 18, 51
# Lengths outside this are treated as invalid input and ignored (with a warning).
VALID_MIN_LEN, VALID_MAX_LEN = 15, 60
# Data-driven: previous cycle lengths differing by >= 8 days (above the 90th percentile in training data)
# roughly doubled the average error of the calendar rule. PROJECT convention, to be reviewed.
HIGH_VARIATION_DAYS = 8
N_LAGS = 3
# States in which cycle-based estimates are paused. The reason is never shown to the user or returned.
PAUSED_STATES = {"active_pregnancy", "loss_confirmed", "postpartum", "paused"}   # 'paused' = generic signal, no reason
IST = timezone(timedelta(hours=5, minutes=30))


def load_artefact(path=DEFAULT_ARTEFACT):
    return json.loads(pathlib.Path(path).read_text())


def _now():
    return datetime.now(IST).isoformat(timespec="seconds")


def _envelope(status, quality, result=None, warnings=None, user_id=None, version="v1"):
    return Envelope(user_id=user_id, status=status, data_quality=quality,
                    result=result or OvulationResult(), warnings=warnings or [],
                    generated_at=_now(), version=version).model_dump(mode="json")


def predict_ovulation(payload, artefact=None, today=None):
    """payload: dict matching OvulationRequest. Returns the shared response envelope as a dict."""
    artefact = artefact or load_artefact()
    today = today or date.today()
    mv = artefact["model_version"]

    # 1. validate input shape
    try:
        req = OvulationRequest.model_validate(payload)
    except ValidationError as e:
        fields = sorted({".".join(str(x) for x in err["loc"]) for err in e.errors()})
        return _envelope("error", "insufficient",
                         warnings=[Warning_(code="INVALID_INPUT",
                                            message="Input could not be read. Check these fields: " + ", ".join(fields))],
                         user_id=(payload or {}).get("user_id") if isinstance(payload, dict) else None)

    # 1b. safety: in these states no estimate is produced. Neutral wording; the reason is never exposed.
    if req.reproductive_state in PAUSED_STATES:
        return _envelope("paused", "not_applicable", user_id=req.user_id,
                         result=OvulationResult(cycle_type_used="not_applicable", model_version=mv),
                         warnings=[Warning_(code="PAUSED", message="Cycle-based estimates are paused.")])

    warnings = []
    if req.last_period_date > today:
        return _envelope("error", "insufficient", user_id=req.user_id,
                         warnings=[Warning_(code="FUTURE_PERIOD_DATE",
                                            message="The last period date is in the future.")])

    # 2. keep only plausible lengths, use the most recent N_LAGS
    valid = [x for x in req.previous_cycle_lengths if VALID_MIN_LEN <= x <= VALID_MAX_LEN]
    dropped = len(req.previous_cycle_lengths) - len(valid)
    if dropped:
        warnings.append(Warning_(code="IMPLAUSIBLE_LENGTH_IGNORED",
                                 message=f"{dropped} cycle length(s) outside {VALID_MIN_LEN}-{VALID_MAX_LEN} days were ignored."))
    lengths = valid[-N_LAGS:]

    if req.pcos_diagnosis_status == "confirmed":
        warnings.append(Warning_(code="PCOS_NOT_MODELLED",
                                 message="This estimate does not use PCOS information. The data it was built from cannot "
                                         "support reliable estimates for PCOS-related cycles."))

    # 3. insufficient history -> no date
    if not lengths:
        return _envelope("insufficient_data", "insufficient", user_id=req.user_id, version="v1",
                         result=OvulationResult(cycle_type_used="insufficient_history",
                                                missing_inputs=["previous_cycle_lengths"], model_version=mv),
                         warnings=warnings + [Warning_(code="INSUFFICIENT_HISTORY",
                                                       message="At least one completed previous cycle length is needed for an estimate.")])

    # 4. estimate
    mean_len = sum(lengths) / len(lengths)
    est = mean_len + artefact["offset_days"]
    half = artefact["interval_half_width_days"]
    day = max(1, round(est))
    lo, hi = max(1, round(est - half)), max(1, round(est + half))

    def to_date(cycle_day):
        return req.last_period_date + timedelta(days=cycle_day - 1)

    quality = "sufficient" if len(lengths) >= N_LAGS else "limited"
    missing = [] if quality == "sufficient" else [f"{N_LAGS - len(lengths)} more completed cycle length(s) for a more reliable estimate"]

    low_conf = quality == "limited"
    if req.pcos_diagnosis_status == "confirmed":
        low_conf = True            # the data behind this estimate cannot validate PCOS-related cycles
    if req.cycle_regularity == "irregular":
        low_conf = True
        warnings.append(Warning_(code="IRREGULAR_CYCLES_REPORTED",
                                 message="Your cycles are recorded as irregular, so this estimate is less reliable."))
    if req.cycle_regularity == "insufficient_history" or req.menstrual_history_reliable is False:
        low_conf = True
        warnings.append(Warning_(code="MENSTRUAL_HISTORY_UNRELIABLE",
                                 message="Your cycle history is not yet reliable enough, so this estimate is less reliable."))
    if len(lengths) >= 2 and (max(lengths) - min(lengths)) >= HIGH_VARIATION_DAYS:
        low_conf = True
        warnings.append(Warning_(code="HIGH_CYCLE_VARIATION",
                                 message="Your recent cycle lengths vary a lot, so this estimate is less reliable."))
    if any(x < TRAIN_MIN_LEN or x > TRAIN_MAX_LEN for x in lengths):
        low_conf = True
        warnings.append(Warning_(code="OUTSIDE_TRAINING_RANGE",
                                 message="A cycle length is outside the range this estimate was built on."))
    if quality == "limited":
        warnings.append(Warning_(code="LIMITED_HISTORY",
                                 message="Only a few previous cycles were available, so the estimate is less reliable."))

    warnings.append(Warning_(code="ESTIMATE_ONLY",
                             message="This is an estimate, not proof of ovulation and not contraception."))

    result = OvulationResult(
        estimated_ovulation_day=day, estimated_ovulation_date=to_date(day),
        range_start_day=lo, range_end_day=hi,
        range_start_date=to_date(lo), range_end_date=to_date(hi),
        cycle_type_used="calendar_previous_cycles",
        confidence_label="low" if low_conf else "moderate",
        missing_inputs=missing, model_version=mv)
    return _envelope("success", quality, result=result, warnings=warnings, user_id=req.user_id, version="v1")
