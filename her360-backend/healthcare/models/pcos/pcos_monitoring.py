"""
HER360 PCOS: monitoring over time (v1)

Compares a user's repeated PCOS screens. Rules only; the app stores each screen (date, answers, band)
and passes the history in. Nothing here is a diagnosis.

Rules
  - Band change since the previous screen: up / down / same.
  - Symptoms that newly appeared (previous answer no, now yes).
  - Newly appearing excess hair growth -> prompt doctor message. 2023 International PCOS Guideline,
    rec 1.3.7: new-onset, severe or worsening hyperandrogenism needs assessment (Teede et al. 2023,
    doi:10.1093/humrep/dead156).
  - Re-screen reminder 6 months after the last screen; screens older than 12 months are marked stale so
    the Coordinator does not combine them with new results. (Project conventions, for clinical review.)
"""
from datetime import date

SYMPTOMS = ["irregular_cycles", "weight_gain", "excess_hair_growth", "skin_darkening", "pimples"]
BAND_ORDER = {"low": 0, "moderate": 1, "higher": 2}
RESCREEN_AFTER_DAYS, STALE_AFTER_DAYS = 182, 365


def track(history, today=None):
    """
    history: list of {"screened_on": date, "answers": {symptom: bool|None}, "risk_band": str|None}, any order.
    Returns the latest screen's status, changes since the previous screen, and any alerts.
    """
    today = today or date.today()
    screens = sorted((h for h in history if h.get("risk_band")), key=lambda h: h["screened_on"])
    out = dict(screens=len(screens), latest_band=None, band_change=None, new_symptoms=[], alerts=[],
               days_since_last_screen=None, rescreen_due=False, latest_is_stale=False)
    if not screens:
        out["alerts"].append("no_screen_yet")
        return out

    latest = screens[-1]
    days = (today - latest["screened_on"]).days
    out.update(latest_band=latest["risk_band"], days_since_last_screen=days,
               rescreen_due=days >= RESCREEN_AFTER_DAYS, latest_is_stale=days > STALE_AFTER_DAYS)
    if out["rescreen_due"]:
        out["alerts"].append("rescreen_due")

    if len(screens) >= 2:
        prev = screens[-2]
        d = BAND_ORDER[latest["risk_band"]] - BAND_ORDER[prev["risk_band"]]
        out["band_change"] = "up" if d > 0 else "down" if d < 0 else "same"
        if d > 0:
            out["alerts"].append("band_increased")
        out["new_symptoms"] = [s for s in SYMPTOMS
                               if prev["answers"].get(s) is False and latest["answers"].get(s) is True]
        if "excess_hair_growth" in out["new_symptoms"]:
            out["alerts"].append("new_hair_growth_see_doctor")      # guideline rec 1.3.7
    return out
