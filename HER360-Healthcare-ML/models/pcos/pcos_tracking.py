"""
HER360 PCOS: "diagnosed with PCOS" mode, lifestyle log and trend analysis (v1). Rules only, no model.

A user who says she has been diagnosed logs her days (any fields optional). This module groups the log into weeks and
reports, in plain words, what is improving, what is getting worse and what is steady, plus how often she met the
guideline activity target.

Trend rule (transparent on purpose): a straight line is fitted to the weekly values of the last `WEEKS` weeks
(at least 3 weeks with data; for weekly totals such as active minutes, only completed weeks). The change it implies over that period must pass a minimum size to count:
  weight 0.5 kg, waist 1 cm, active minutes 30 min/week, strength 0.5 days/week, sleep 0.5 h/night,
  symptom scores (0-10) 1 point. Otherwise "stable". Lower is better for weight, waist and symptoms;
  higher is better for activity, strength and sleep.
Activity target: 2023 International PCOS Guideline rec 3.4.3 (Teede et al., doi:10.1093/humrep/dead156),
via pcos_lifestyle.activity_targets. Nothing here is a diagnosis or a treatment decision.
"""
from collections import defaultdict
from datetime import date, timedelta

import numpy as np

from pcos_lifestyle import activity_targets

WEEKS = 8
FIELDS = {   # name: (label, unit, higher_is_better, minimum meaningful change over the period, weekly aggregation)
    "active_min": ("Active minutes (moderate-equivalent)", "min/week", True, 30, "sum"),
    "strength_days": ("Strength-training days", "days/week", True, 0.5, "count"),
    "sleep_hours": ("Sleep", "h/night", True, 0.5, "mean"),
    "weight_kg": ("Weight", "kg", False, 0.5, "mean"),
    "waist_cm": ("Waist", "cm", False, 1.0, "mean"),
    "acne": ("Acne", "0-10", False, 1, "mean"),
    "hair_growth": ("Excess hair growth", "0-10", False, 1, "mean"),
    "mood_low": ("Low mood", "0-10", False, 1, "mean"),
    "fatigue": ("Fatigue", "0-10", False, 1, "mean"),
    "cravings": ("Sugar cravings", "0-10", False, 1, "mean"),
}
SCORES = ["acne", "hair_growth", "mood_low", "fatigue", "cravings"]


def _week_start(d): return d - timedelta(days=d.weekday())


def weekly(entries):
    """entries: list of dicts with 'day' (date) and any of: moderate_min, vigorous_min, strength (bool), sleep_hours,
    weight_kg, waist_cm, acne, hair_growth, mood_low, fatigue, cravings (0-10), period_started (bool)."""
    by_week = defaultdict(lambda: defaultdict(list))
    for e in entries:
        d = e["day"] if isinstance(e["day"], date) else date.fromisoformat(str(e["day"]))
        w = by_week[_week_start(d)]
        mod, vig = e.get("moderate_min"), e.get("vigorous_min")
        if mod is not None or vig is not None:
            w["active_min"].append((mod or 0) + 2 * (vig or 0))     # 1 vigorous min ~ 2 moderate (150 vs 75 in rec 3.4.3)
        if e.get("strength"): w["strength_days"].append(d)
        for k in ("sleep_hours", "weight_kg", "waist_cm", *SCORES):
            if e.get(k) is not None: w[k].append(float(e[k]))
        w["logged_days"].append(d)
    rows = []
    for ws in sorted(by_week):
        w = by_week[ws]; row = dict(week_start=ws, logged_days=len(set(w["logged_days"])))
        for k, (_, _, _, _, agg) in FIELDS.items():
            v = w.get(k)
            if not v: row[k] = None
            elif agg == "sum": row[k] = float(sum(v))
            elif agg == "count": row[k] = len(set(v))
            else: row[k] = round(float(np.mean(v)), 2)
        rows.append(row)
    return rows


def _trend(weeks, key, this_week=None):
    label, unit, higher_better, min_change, agg = FIELDS[key]
    # totals (minutes, strength days) of the week still running are incomplete: leave that week out for them
    pts = [(i, w[key]) for i, w in enumerate(weeks)
           if w.get(key) is not None and not (agg in ("sum", "count") and w["week_start"] == this_week)]
    if len(pts) < 3:
        return dict(measure=key, label=label, direction="not_enough_data", weeks_with_data=len(pts))
    x, y = np.array([p[0] for p in pts], float), np.array([p[1] for p in pts], float)
    slope = float(np.polyfit(x, y, 1)[0])
    change = slope * (x.max() - x.min())
    if abs(change) < min_change:
        direction = "stable"
    else:
        direction = "improving" if (change > 0) == higher_better else "worsening"
    return dict(measure=key, label=label, unit=unit, direction=direction, change_over_period=round(change, 2),
                first=round(float(y[0]), 2), latest=round(float(y[-1]), 2), weeks_with_data=len(pts))


def analyse_log(entries, age=None, goal="health", today=None):
    today = today or date.today()
    start = _week_start(today) - timedelta(weeks=WEEKS - 1)
    entries = [e for e in entries if (e["day"] if isinstance(e["day"], date) else date.fromisoformat(str(e["day"]))) >= start]
    weeks = weekly(entries)
    out = dict(feature="pcos_lifestyle_trends", weeks=weeks, trends=[], highlights=[], status="success", version="v1")
    if not weeks:
        out.update(status="insufficient_data", highlights=["Start logging to see your trends (3 weeks needed for a trend)."])
        return out
    tgt = activity_targets(age, goal)
    need = tgt["moderate_min_per_week"]
    complete = [w for w in weeks if w["week_start"] < _week_start(today)] or weeks     # current week is still running
    met = [w for w in complete if (w.get("active_min") or 0) >= need]
    streak = 0
    for w in reversed(complete):
        if (w.get("active_min") or 0) >= need: streak += 1
        else: break
    out["activity_target"] = dict(target_min_per_week=need, weeks_met=len(met), weeks_counted=len(complete), current_streak=streak)
    trends = [_trend(weeks, k, _week_start(today)) for k in FIELDS]
    out["trends"] = trends
    good = [t["label"] for t in trends if t["direction"] == "improving"]
    bad = [t["label"] for t in trends if t["direction"] == "worsening"]
    hl = [f"You met the activity target ({need} min/week) in {len(met)} of {len(complete)} week(s)"
          + (f", and the last {streak} in a row." if streak > 1 else ".")]
    if good: hl.append("Improving: " + ", ".join(good) + ".")
    if bad: hl.append("Getting worse: " + ", ".join(bad) + ". Consider mentioning this at your next check-up.")
    if not good and not bad: hl.append("Your logged measures are steady so far (a trend needs at least 3 weeks of data).")
    w = next((t for t in trends if t["measure"] == "weight_kg" and t["direction"] != "not_enough_data"), None)
    if w and w["direction"] == "worsening" and w["change_over_period"] >= 2:
        hl.append("Weight has gone up by 2 kg or more over these weeks; a doctor or dietitian can help.")
    m = next((t for t in trends if t["measure"] == "mood_low" and t["direction"] != "not_enough_data"), None)
    if m and m["latest"] >= 7:
        hl.append("Your low-mood score is high. Please talk to a doctor or counsellor; support is part of PCOS care.")
    out["highlights"] = hl
    out["note"] = "Trends describe your own log only; they are not a diagnosis or a treatment decision."
    return out
