"""
HER360 Fertility - Ovulation Predictor: confidence-gated inference service (v2)

Pure Python: no web framework, no training code, no clinical diagnosis claims.
Uses ovulation_calendar_v1.json as the base offset/range reference and gates
estimates based on cycle variability, history availability, and biomarker signals.
"""
import json
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

_ROOT = next(
    p for p in pathlib.Path(__file__).resolve().parents
    if (p / "integration" / "fertility").exists()
)
sys.path.insert(0, str(_ROOT / "integration" / "fertility"))

from pydantic import ValidationError
from ovulation_schemas_v2 import (
    EnvelopeV2,
    OvulationRequestV2,
    OvulationResultV2,
    WarningV2,
)

DEFAULT_ARTEFACT = pathlib.Path(__file__).resolve().parent / "ovulation_calendar_v1.json"

TRAIN_MIN_LEN, TRAIN_MAX_LEN = 18, 51
VALID_MIN_LEN, VALID_MAX_LEN = 15, 60
HIGH_VARIATION_DAYS = 8
N_LAGS = 3
PAUSED_STATES = {"active_pregnancy", "loss_confirmed", "postpartum", "paused"}
IST = timezone(timedelta(hours=5, minutes=30))


def load_artefact(path=DEFAULT_ARTEFACT):
    return json.loads(pathlib.Path(path).read_text())


def _now():
    return datetime.now(IST).isoformat(timespec="seconds")


def _envelope(status, quality, result=None, warnings=None, user_id=None):
    return EnvelopeV2(
        user_id=user_id,
        status=status,
        data_quality=quality,
        result=result or OvulationResultV2(),
        warnings=warnings or [],
        generated_at=_now(),
        version="v2",
    ).model_dump(mode="json")


def _classify_signals(req: OvulationRequestV2):
    pre_ovulation = []
    if req.lh_surge_positive is True:
        pre_ovulation.append("lh_surge_positive")
    if req.cervical_mucus_peak is True:
        pre_ovulation.append("cervical_mucus_peak")

    post_ovulation = []
    if req.bbt_rise_detected is True:
        post_ovulation.append("bbt_rise_detected")

    return pre_ovulation, post_ovulation


# Days from a dated sign to ovulation: (earliest, most likely, latest). Rules, not a trained model; for clinical review.
#   LH test: ovulation about 16-48 hours after the surge starts (HealthLink BC, "Find Your Ovulation Day").
#   Temperature: rises about a day after ovulation, so ovulation has already happened (same source).
#   Mucus: clear and stretchy up to the day of ovulation, then changes (same source); widened by the project.
SIGN_WINDOWS = {
    "lh_surge_positive": ("lh_surge_date", 0, 1, 2),
    "bbt_rise_detected": ("bbt_rise_date", -2, -1, 0),
    "cervical_mucus_peak": ("cervical_mucus_peak_date", -2, 0, 2),
}
SIGNS_VERSION = "ovulation-signs-rules-v1"


def _dated_signs(req, today):
    """Dated signs seen in the current cycle, most informative first. Older or future dates are ignored."""
    out = []
    for name, (field, lo, mid, hi) in SIGN_WINDOWS.items():
        d = getattr(req, field)
        if d is not None and req.last_period_date <= d <= today:
            out.append((name, d + timedelta(days=lo), d + timedelta(days=mid), d + timedelta(days=hi)))
    return out


def _estimate_from_signs(req, signs, today, lengths):
    """Window from what she observed, used instead of the calendar. Works for irregular cycles and PCOS."""
    name, lo, mid, hi = signs[0]
    lo = max(lo, req.last_period_date)
    warnings, conf = [], "moderate"
    if any(l > hi or h < lo for _, l, _, h in signs[1:]):
        conf = "low"
        warnings.append(WarningV2(code="SIGNS_DISAGREE", message=(
            "The signs you logged point to different days, so this window is uncertain. Check the dates you entered.")))
    if name == "cervical_mucus_peak":
        conf = "low"
    if req.pcos_diagnosis_status == "confirmed":
        conf = "low"
        warnings.append(WarningV2(code="PCOS_SIGNS_LESS_RELIABLE", message=(
            "With PCOS an ovulation test can be positive without ovulation. A later temperature rise makes it more likely "
            "that ovulation happened; a doctor can confirm it.")))
    passed = hi < today
    if passed:
        warnings.append(WarningV2(code="WINDOW_PASSED", message="By these signs, the ovulation window of this cycle has passed."))
    warnings.append(WarningV2(code="ESTIMATE_ONLY", message="This is an estimate, not proof of ovulation and not contraception."))
    day = lambda d: (d - req.last_period_date).days + 1
    return _envelope("success", "sufficient" if len(lengths) >= N_LAGS else "limited", user_id=req.user_id, warnings=warnings,
                     result=OvulationResultV2(
                         estimated_ovulation_day=day(max(mid, lo)), estimated_ovulation_date=max(mid, lo),
                         range_start_day=day(lo), range_end_day=day(hi), range_start_date=lo, range_end_date=hi,
                         window_passed=passed, signals_used=[s[0] for s in signs], cycle_type_used="observed_signs",
                         confidence_label=conf, model_version=SIGNS_VERSION))


def predict_ovulation_v2(payload, artefact=None, today=None):
    """Confidence-gated ovulation estimation with pre/post-ovulation signal handling."""
    artefact = artefact or load_artefact()
    today = today or date.today()
    mv = artefact["model_version"]

    try:
        req = OvulationRequestV2.model_validate(payload)
    except ValidationError as e:
        fields = sorted({".".join(str(x) for x in err["loc"]) for err in e.errors()})
        return _envelope(
            "error",
            "insufficient",
            warnings=[
                WarningV2(
                    code="INVALID_INPUT",
                    message="Input could not be read. Check these fields: " + ", ".join(fields),
                )
            ],
            user_id=(payload or {}).get("user_id") if isinstance(payload, dict) else None,
        )

    if req.reproductive_state in PAUSED_STATES:
        return _envelope(
            "paused",
            "not_applicable",
            user_id=req.user_id,
            result=OvulationResultV2(cycle_type_used="not_applicable", model_version=mv),
            warnings=[WarningV2(code="PAUSED", message="Cycle-based estimates are paused.")],
        )

    warnings = []
    if req.last_period_date > today:
        return _envelope(
            "error",
            "insufficient",
            user_id=req.user_id,
            warnings=[
                WarningV2(code="FUTURE_PERIOD_DATE", message="The last period date is in the future.")
            ],
        )

    valid = [x for x in req.previous_cycle_lengths if VALID_MIN_LEN <= x <= VALID_MAX_LEN]
    dropped = len(req.previous_cycle_lengths) - len(valid)
    if dropped:
        warnings.append(
            WarningV2(
                code="IMPLAUSIBLE_LENGTH_IGNORED",
                message=f"{dropped} cycle length(s) outside {VALID_MIN_LEN}-{VALID_MAX_LEN} days were ignored.",
            )
        )
    lengths = valid[-N_LAGS:]

    signs = _dated_signs(req, today)
    if signs:                                        # what she observed this cycle beats a calendar average
        env = _estimate_from_signs(req, signs, today, lengths)
        env["warnings"] = [w.model_dump() for w in warnings] + env["warnings"]
        return env

    if req.pcos_diagnosis_status == "confirmed":
        warnings.append(
            WarningV2(
                code="PCOS_NOT_MODELLED",
                message=(
                    "This tool does not diagnose PCOS or confirm ovulation. Cycle-based estimates "
                    "are not validated for PCOS or irregular cycles."
                ),
            )
        )

    if not lengths:
        return _envelope(
            "insufficient_data",
            "insufficient",
            user_id=req.user_id,
            result=OvulationResultV2(
                cycle_type_used="insufficient_history",
                missing_inputs=["previous_cycle_lengths"],
                model_version=mv,
            ),
            warnings=warnings
            + [
                WarningV2(
                    code="INSUFFICIENT_HISTORY",
                    message="At least one completed previous cycle length is needed for an estimate.",
                )
            ],
        )

    quality = "sufficient" if len(lengths) >= N_LAGS else "limited"
    missing = (
        []
        if quality == "sufficient"
        else [f"{N_LAGS - len(lengths)} more completed cycle length(s) for fuller history"]
    )

    has_high_var = len(lengths) >= 2 and (max(lengths) - min(lengths)) >= HIGH_VARIATION_DAYS
    is_irregular_context = (
        req.cycle_regularity == "irregular"
        or req.menstrual_history_reliable is False
        or req.pcos_diagnosis_status == "confirmed"
        or has_high_var
    )
    pre_signals, post_signals = _classify_signals(req)
    signals = pre_signals + post_signals

    # Tier 3: Abstain when irregular/high-variation cycle has no supporting physiological signals
    if is_irregular_context and not signals:
        warnings.append(
            WarningV2(
                code="ABSTAINED_HIGH_UNCERTAINTY",
                message=(
                    "Abstained from predicting a specific ovulation date due to cycle variability or "
                    "irregularity without supporting LH, cervical mucus, or BBT signals. "
                    "Consider tracking daily observations or consulting a clinician."
                ),
            )
        )
        warnings.append(
            WarningV2(
                code="ESTIMATE_ONLY",
                message="This is an estimate, not proof of ovulation and not contraception.",
            )
        )
        return _envelope(
            "abstained",
            quality,
            user_id=req.user_id,
            result=OvulationResultV2(
                cycle_type_used="abstained_high_uncertainty",
                confidence_label="low",
                signals_used=[],
                missing_inputs=missing + ["lh_surge_positive", "cervical_mucus_peak", "bbt_rise_detected"],
                model_version=mv,
            ),
            warnings=warnings,
        )

    # Tier 1 / Tier 2: Calendar estimate with distinct pre- vs post-ovulation signal widening
    mean_len = sum(lengths) / len(lengths)
    est = mean_len + artefact["offset_days"]
    base_half = artefact["interval_half_width_days"]

    widen = False
    half = base_half
    if is_irregular_context and signals:
        widen = True
        if pre_signals:
            half = base_half * 1.5
        else:
            # Post-ovulation BBT rise alone in an irregular/high-variation context uses a wider window
            half = base_half * 1.8
            warnings.append(
                WarningV2(
                    code="POST_OVULATION_BBT_ONLY",
                    message=(
                        "Only a BBT temperature rise was reported; ovulation may have already passed "
                        "and the estimate window is widened."
                    ),
                )
            )

    day = max(1, round(est))
    lo, hi = max(1, round(est - half)), max(1, round(est + half))

    def to_date(cycle_day):
        return req.last_period_date + timedelta(days=cycle_day - 1)

    low_conf = quality == "limited" or is_irregular_context
    if req.cycle_regularity == "irregular":
        warnings.append(
            WarningV2(
                code="IRREGULAR_CYCLES_REPORTED",
                message="Irregular cycles reported; interpret window with low confidence.",
            )
        )
    if req.menstrual_history_reliable is False or req.cycle_regularity == "insufficient_history":
        warnings.append(
            WarningV2(
                code="MENSTRUAL_HISTORY_UNRELIABLE",
                message="Cycle history reliability is limited; confidence is lowered.",
            )
        )
    if has_high_var:
        warnings.append(
            WarningV2(
                code="HIGH_CYCLE_VARIATION",
                message="Recent cycle lengths vary substantially; uncertainty range is widened.",
            )
        )
    if any(x < TRAIN_MIN_LEN or x > TRAIN_MAX_LEN for x in lengths):
        low_conf = True
        warnings.append(
            WarningV2(
                code="OUTSIDE_TRAINING_RANGE",
                message="A cycle length is outside the training range.",
            )
        )
    if quality == "limited":
        warnings.append(
            WarningV2(
                code="LIMITED_HISTORY",
                message="Fewer than 3 previous cycles available; confidence is lowered.",
            )
        )
    warnings.append(
        WarningV2(
            code="ESTIMATE_ONLY",
            message="This is an estimate, not proof of ovulation and not contraception.",
        )
    )

    result = OvulationResultV2(
        estimated_ovulation_day=day,
        estimated_ovulation_date=to_date(day),
        range_start_day=lo,
        range_end_day=hi,
        range_start_date=to_date(lo),
        range_end_date=to_date(hi),
        window_widened=widen,
        signals_used=signals,
        cycle_type_used="multi_signal_widened_window" if widen else "calendar_previous_cycles",
        confidence_label="low" if low_conf else "moderate",
        missing_inputs=missing,
        model_version=mv,
    )
    return _envelope("success", quality, result=result, warnings=warnings, user_id=req.user_id)
