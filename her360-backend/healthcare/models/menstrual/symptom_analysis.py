"""
HER360 Menstrual: symptom patterns and lifestyle association, from ONE user's own log (v1)

No dataset with symptoms or lifestyle per cycle was available, so nothing here is trained. Each user is
analysed on her own history, with minimum-data rules so that chance patterns are not reported.
The detection and false-alarm rates of these rules were measured on labelled synthetic users
(notebooks/menstrual/11_symptom_lifestyle_synthetic_check.py).

What it reports
  1. Typical period pain (median of the worst pain on the first 3 days of each period).
  2. Pain trend across periods: Spearman correlation with period number (needs 4+ periods).
  3. Long bleeding: more than 8 bleeding days in a period (FIGO "prolonged"), from the flow log.
  4. Cyclical symptoms: a symptom logged much more often in the 7 days before a period than on other
     non-period days (needs 2+ cycles and enough logged days in both windows).
  5. Lifestyle links: Spearman correlation between a cycle's average sleep / stress / exercise and that
     cycle's length and pain (needs 9+ cycles; reported only if |rho| >= 0.5 and p < 0.05/6, a Bonferroni
     correction for the 6 pairs tested). Always worded as "moved together", never as a cause.
     Why so strict: on synthetic users with NO real pattern, plain p < 0.05 reported a false lifestyle link
     for about 1 user in 4; the correction plus 9 cycles brings that to about 1 in 20 (see notebook 11).
"""
from datetime import timedelta
from statistics import median

from scipy.stats import spearmanr

PREMENSTRUAL_DAYS = 7
PERIOD_PAIN_DAYS = 3
MIN_PERIODS_TREND = 4
MIN_CYCLES_LIFESTYLE = 9
MIN_DAYS_PER_WINDOW = 5
RHO_MIN = 0.5
PAIN_P_MAX = 0.05                 # one test per user
LIFESTYLE_P_MAX = 0.05 / 6        # 6 habit-outcome pairs per user (Bonferroni)
CYCLICAL_RATIO, CYCLICAL_MIN_RATE = 2.0, 0.3
PROLONGED_DAYS = 8
BLEEDING = {"spotting", "light", "medium", "heavy"}


def _pain_level(score):
    if score is None:
        return None
    return "none" if score == 0 else "mild" if score <= 3 else "moderate" if score <= 6 else "severe"


def analyse_symptoms(period_start_dates, days):
    """
    period_start_dates: list of datetime.date (any order).
    days: list of dicts or SymptomDay models (one per logged day).
    """
    starts = sorted(set(period_start_dates))
    days = sorted((d if isinstance(d, dict) else d.model_dump() for d in days), key=lambda d: d["day"])
    by_day = {d["day"]: d for d in days}
    out = dict(typical_period_pain=None, pain_trend=None, prolonged_bleeding_periods=0,
               cyclical_symptoms=[], lifestyle_links=[], notes=[])
    if not starts or not days:
        out["notes"].append("not_enough_log")
        return out

    # 1-3: per period
    period_pain, bleed_days = [], []
    for i, s in enumerate(starts):
        first = [by_day.get(s + timedelta(k), {}).get("pain") for k in range(PERIOD_PAIN_DAYS)]
        first = [p for p in first if p is not None]
        period_pain.append(max(first) if first else None)
        end = starts[i + 1] if i + 1 < len(starts) else s + timedelta(days=15)
        flows = [by_day[d]["flow"] for d in by_day if s <= d < end and by_day[d].get("flow")]
        bleed_days.append(sum(f in BLEEDING for f in flows) if flows else None)

    known_pain = [p for p in period_pain if p is not None]
    if known_pain:
        out["typical_period_pain"] = _pain_level(median(known_pain))
    if len(known_pain) >= MIN_PERIODS_TREND and len(set(known_pain)) < 2:
        out["pain_trend"] = "stable"
    elif len(known_pain) >= MIN_PERIODS_TREND:
        rho, p = spearmanr(range(len(known_pain)), known_pain)
        if abs(rho) >= RHO_MIN and p < PAIN_P_MAX:
            out["pain_trend"] = "worsening" if rho > 0 else "improving"
        else:
            out["pain_trend"] = "stable"
    out["prolonged_bleeding_periods"] = sum(1 for b in bleed_days if b is not None and b > PROLONGED_DAYS)

    # 4: cyclical symptoms (premenstrual window vs other non-period days)
    complete_cycles = list(zip(starts, starts[1:]))
    if len(complete_cycles) >= 2:
        pre, other = [], []
        for s, nxt in complete_cycles:
            for d in by_day:
                if s + timedelta(PERIOD_PAIN_DAYS + 2) <= d < nxt:
                    (pre if d >= nxt - timedelta(PREMENSTRUAL_DAYS) else other).append(by_day[d])
        if len(pre) >= MIN_DAYS_PER_WINDOW and len(other) >= MIN_DAYS_PER_WINDOW:
            for sym in sorted({s for d in days for s in d.get("symptoms", [])}):
                a = sum(sym in d.get("symptoms", []) for d in pre) / len(pre)
                b = sum(sym in d.get("symptoms", []) for d in other) / len(other)
                if a >= CYCLICAL_MIN_RATE and a >= CYCLICAL_RATIO * max(b, 0.05):
                    out["cyclical_symptoms"].append(dict(symptom=sym, before_period=round(a, 2), other_days=round(b, 2)))

    # 5: lifestyle links, one row per complete cycle
    rows = []
    for (s, nxt), pain in zip(complete_cycles, period_pain):
        logged = [by_day[d] for d in by_day if s <= d < nxt]

        def avg(key):
            vals = [d[key] for d in logged if d.get(key) is not None]
            return sum(vals) / len(vals) if len(vals) >= MIN_DAYS_PER_WINDOW else None

        rows.append(dict(cycle_length=(nxt - s).days, pain=pain,
                         sleep_hours=avg("sleep_hours"), stress=avg("stress"), exercise_minutes=avg("exercise_minutes")))
    if len(rows) >= MIN_CYCLES_LIFESTYLE:
        for habit in ("sleep_hours", "stress", "exercise_minutes"):
            for outcome in ("cycle_length", "pain"):
                pairs = [(r[habit], r[outcome]) for r in rows if r[habit] is not None and r[outcome] is not None]
                if len(pairs) < MIN_CYCLES_LIFESTYLE:
                    continue
                x, y = zip(*pairs)
                if len(set(x)) < 2 or len(set(y)) < 2:
                    continue
                rho, p = spearmanr(x, y)
                if abs(rho) >= RHO_MIN and p < LIFESTYLE_P_MAX:
                    out["lifestyle_links"].append(dict(habit=habit, outcome=outcome, rho=round(float(rho), 2),
                                                       p=round(float(p), 3), cycles=len(pairs),
                                                       direction="together" if rho > 0 else "opposite"))
    else:
        out["notes"].append(f"lifestyle_needs_{MIN_CYCLES_LIFESTYLE}_cycles")
    return out
