"""
Synthetic check of symptom_analysis.py. ALL DATA HERE IS GENERATED, NOT REAL.

No real dataset has symptoms or lifestyle logged per cycle, so the analysis cannot be trained or validated
on real users. Instead we generate users where we KNOW the truth:
  - "null" users: no real patterns (lifestyle, symptoms and pain vary at random)
  - "effect" users: planted patterns (stress lengthens cycles, low mood clusters before periods,
    period pain worsens over time)
and measure how often the rules find planted patterns (detection rate) and how often they report
patterns in null users (false-alarm rate), for 6, 9 and 12 logged cycles.

Usage: python 11_symptom_lifestyle_synthetic_check.py
"""
import pathlib
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "models" / "menstrual"))
import symptom_analysis as sa

N_USERS = 300
LOG_RATE = 0.7          # share of days the user actually logs


def make_user(rng, n_cycles, effect):
    base = rng.normal(29, 2)
    start, starts, days = date(2025, 1, 1), [], []
    stresses = rng.uniform(2, 8, n_cycles)
    for c in range(n_cycles + 1):
        starts.append(start)
        if c == n_cycles:
            break
        stress = stresses[c]
        length = base + (0.9 * (stress - 5) if effect else 0) + rng.normal(0, 1.2)
        length = int(np.clip(round(length), 21, 40))
        pain_level = (3 + 0.5 * c if effect else 4) + rng.normal(0, 1)
        sleep = rng.normal(7, 0.6)
        exercise = rng.uniform(10, 50)
        for k in range(length):
            if rng.random() > LOG_RATE:
                continue
            day = start + timedelta(days=k)
            premenstrual = k >= length - 7
            sym = []
            if rng.random() < (0.6 if (effect and premenstrual) else 0.12):
                sym.append("low_mood")
            if rng.random() < 0.15:
                sym.append("fatigue")
            days.append(dict(day=day, flow="medium" if k < 5 else "none",
                             pain=int(np.clip(round(pain_level + rng.normal(0, 0.7)), 0, 10)) if k < 3 else 0,
                             symptoms=sym, sleep_hours=round(sleep + rng.normal(0, 0.8), 1),
                             stress=int(np.clip(round(stress + rng.normal(0, 1.2)), 0, 10)),
                             exercise_minutes=int(max(0, exercise + rng.normal(0, 10)))))
        start += timedelta(days=length)
    return starts, days


def run(p_max, min_cycles):
    sa.LIFESTYLE_P_MAX, sa.MIN_CYCLES_LIFESTYLE = p_max, min_cycles
    rng = np.random.default_rng(7)
    rows = []
    for n_cycles in (6, 9, 12):
        for effect in (False, True):
            for _ in range(N_USERS):
                starts, days = make_user(rng, n_cycles, effect)
                out = sa.analyse_symptoms(starts, days)
                links = {(l["habit"], l["outcome"]) for l in out["lifestyle_links"]}
                rows.append(dict(
                    cycles=n_cycles, users="effect" if effect else "null",
                    stress_cycle_found=("stress", "cycle_length") in links,
                    any_lifestyle_link=bool(links),
                    other_lifestyle_link=bool(links - {("stress", "cycle_length")}),
                    low_mood_cyclical=any(s["symptom"] == "low_mood" for s in out["cyclical_symptoms"]),
                    fatigue_cyclical=any(s["symptom"] == "fatigue" for s in out["cyclical_symptoms"]),
                    pain_worsening=out["pain_trend"] == "worsening"))
    return pd.DataFrame(rows).groupby(["users", "cycles"]).mean().round(2)


pd.set_option("display.width", 200)
for p_max, min_cycles, label in [(0.05, 6, "p < 0.05, from 6 cycles (rejected)"),
                                 (0.05 / 6, 9, "p < 0.05/6, from 9 cycles (used in symptom_analysis.py)")]:
    print(f"\n=== lifestyle rule: {label} ===")
    print("null users: every True is a FALSE alarm. effect users: stress->cycle, low mood and pain worsening are planted;")
    print("fatigue and other lifestyle links are not planted, so those are false alarms there too.\n")
    print(run(p_max, min_cycles).to_string())
