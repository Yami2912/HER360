"""
HER360 PCOS: ultrasound REPORT explainer (v1). Rules only, no model.

The user types the numbers a radiologist already wrote in her pelvic ultrasound report. The app checks them against the
2023 International PCOS Guideline thresholds for polycystic ovarian morphology (PCOM) and explains the result in plain
words. This is usually more reliable than the image model, because the measurements were made by the radiologist.

Source: 2023 International Evidence-based Guideline for the Assessment and Management of PCOS
(Teede et al., Human Reproduction 2023, doi:10.1093/humrep/dead156; also J Clin Endocrinol Metab, doi:10.1210/clinem/dgad463)
  rec 1.4.1  follicle number per ovary (FNPO) is the most effective ultrasound marker in adults
  rec 1.4.4  FNPO >= 20 in at least one ovary = PCOM threshold in adults
  rec 1.4.5  with older technology or poor images: ovarian volume >= 10 mL or follicle number per section (FNPS) >= 10
             in at least one ovary
  rec 1.4.6  no definitive PCOM criteria in adolescents, so ultrasound is not used for PCOS in adolescents
  rec 1.4.7  the transvaginal approach is the most accurate
  rec 1.1.4  full reproductive maturity: 8 years after the first period (project rule for "adolescent" here)

Never a diagnosis: PCOM is only one of three features, and other conditions must be excluded by a doctor.
"""
from datetime import datetime, timezone

GUIDELINE = "2023 International PCOS Guideline (Teede et al., doi:10.1093/humrep/dead156)"
FNPO_MIN, FNPS_MIN, VOLUME_MIN_ML = 20, 10, 10.0
YEARS_TO_MATURITY = 8


def _w(code, msg): return dict(code=code, message=msg)


def _max(*vals):
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def explain_report(user_id=None, age=None, age_at_first_period=None,
                   follicles_left=None, follicles_right=None,
                   follicles_per_section_left=None, follicles_per_section_right=None,
                   volume_left_ml=None, volume_right_ml=None,
                   scan_route=None, reproductive_state="cycle_tracking"):
    """
    follicles_*: follicle number per ovary (whole-ovary count), as written in the report.
    follicles_per_section_*: follicles in a single cross-section (older reports).
    volume_*_ml: ovarian volume in mL. scan_route: "transvaginal" | "transabdominal" | None.
    Returns the shared HER360 envelope; result.pcom is "met", "not_met" or "not_assessed".
    """
    warnings, reasons, values = [], [], {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    env = lambda status, quality, result: dict(user_id=user_id, feature="pcos_ultrasound_report", status=status,
                                               data_quality=quality, result=result, warnings=warnings,
                                               generated_at=now, version="v1")
    if reproductive_state in ("active_pregnancy", "loss_confirmed", "postpartum", "paused"):
        return env("paused", "not_applicable", dict(pcom="not_assessed"))

    if age is not None:
        first = age_at_first_period
        if first is None:
            first = 12
            warnings.append(_w("AGE_AT_FIRST_PERIOD_ASSUMED", "Age at first period not given; 12 was assumed."))
        if age - first < YEARS_TO_MATURITY:
            warnings.append(_w("ADOLESCENT_NO_PCOM_CRITERIA",
                               "The 2023 guideline has no ultrasound criteria for polycystic ovaries before full "
                               "reproductive maturity (about 8 years after the first period), because many follicles "
                               "are normal at this age. Cycles and symptoms are used instead."))
            return env("insufficient_data", "not_applicable",
                       dict(pcom="not_assessed", explanation="Ultrasound is not used for PCOS at your stage of "
                            "development. This is normal and not a sign of a problem.", source=f"{GUIDELINE}, rec 1.4.6, 1.1.4"))
    else:
        warnings.append(_w("AGE_MISSING", "Age not given; the adult thresholds were applied."))

    fnpo = _max(follicles_left, follicles_right)
    fnps = _max(follicles_per_section_left, follicles_per_section_right)
    vol = _max(volume_left_ml, volume_right_ml)
    values = dict(highest_follicle_count_per_ovary=fnpo, highest_follicles_per_section=fnps, largest_ovarian_volume_ml=vol)
    if fnpo is None and fnps is None and vol is None:
        warnings.append(_w("NO_MEASUREMENTS", "Enter at least one number from the report: follicles per ovary, "
                                              "follicles per section, or ovarian volume."))
        return env("insufficient_data", "insufficient", dict(pcom="not_assessed", values=values))

    if fnpo is not None:                       # preferred marker (rec 1.4.1, 1.4.4)
        met = fnpo >= FNPO_MIN
        reasons.append(f"Follicles per ovary: {fnpo} ({'at or above' if met else 'below'} the threshold of {FNPO_MIN}).")
        marker = "follicle_number_per_ovary"
        if not met and ((vol is not None and vol >= VOLUME_MIN_ML) or (fnps is not None and fnps >= FNPS_MIN)):
            warnings.append(_w("MARKERS_DISAGREE", "The follicle count is below 20 but the volume or per-section count is "
                                                   "high. The guideline prefers the whole-ovary follicle count; ask your "
                                                   "doctor about the difference."))
    else:                                       # older reports (rec 1.4.5)
        met = (vol is not None and vol >= VOLUME_MIN_ML) or (fnps is not None and fnps >= FNPS_MIN)
        if vol is not None:
            reasons.append(f"Largest ovarian volume: {vol:g} mL ({'at or above' if vol >= VOLUME_MIN_ML else 'below'} "
                           f"the threshold of {VOLUME_MIN_ML:g} mL).")
        if fnps is not None:
            reasons.append(f"Follicles in one section: {fnps} ({'at or above' if fnps >= FNPS_MIN else 'below'} "
                           f"the threshold of {FNPS_MIN}).")
        marker = "ovarian_volume_or_follicles_per_section"
        warnings.append(_w("SECONDARY_MARKER", "The report has no whole-ovary follicle count, so volume or the per-section "
                                               "count was used. These are accepted when older equipment is used."))
    if scan_route == "transabdominal":
        warnings.append(_w("TRANSABDOMINAL", "This was an abdominal scan. The guideline says a transvaginal scan is the "
                                             "most accurate, so follicles may have been under-counted."))

    if met:
        expl = ("Your report shows polycystic ovarian morphology (PCOM): the ovary has more small follicles or a larger "
                "volume than the guideline threshold. PCOM alone is NOT PCOS: many people without PCOS have it. PCOS needs "
                "two of three features (irregular cycles, signs of high androgens such as excess hair growth, and PCOM), "
                "and a doctor must rule out other causes.")
    else:
        expl = ("Your report does not meet the guideline threshold for polycystic ovarian morphology. PCOS can still be "
                "diagnosed without it, if you have both irregular cycles and signs of high androgens, so mention your "
                "cycles and symptoms to your doctor.")
    return env("success", "sufficient", dict(pcom="met" if met else "not_met", marker_used=marker, values=values,
                                             reasons=reasons, explanation=expl, suggest_doctor=bool(met),
                                             source=f"{GUIDELINE}, rec 1.4.1, 1.4.4, 1.4.5, 1.4.7"))


def to_ultrasound_envelope(report_env):
    """Shape a report result like the image module's output, so pcos_summary can use it as the PCOM feature."""
    r = report_env.get("result", {})
    finding = {"met": "pcom_pattern_likely", "not_met": "pcom_pattern_unlikely"}.get(r.get("pcom"), "not_assessed")
    return dict(user_id=report_env.get("user_id"), feature="pcos_ultrasound", status=report_env.get("status"),
                data_quality=report_env.get("data_quality"),
                result=dict(ultrasound_finding=finding, source="radiology_report"), warnings=report_env.get("warnings", []))
