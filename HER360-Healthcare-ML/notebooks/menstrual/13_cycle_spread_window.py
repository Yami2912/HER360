"""
Cycle model: should the refusal rule and the range width use her WHOLE history, or only recent cycles?

Problem found in the code review (5 Dec): spread is measured over the whole history, so one unusual cycle
(e.g. 50 days after an illness) makes the model refuse for about 40 regular cycles afterwards.

Compared: spread from all cycles (current), the last 12, the last 6. Everything else unchanged
(recency-weighted average, refusal below 3 cycles or spread above 4 days, range = estimate +/- multiplier x spread).
Same protocol as E9/E12: 5 folds split by woman with our own seeded assignment; the range multiplier is
learned on the training women only, from the cases the app would answer.

Usage: python 13_cycle_spread_window.py [FedCycleData071012.csv]
"""
import pathlib
import sys

import numpy as np
import pandas as pd

HERE = pathlib.Path(__file__).resolve()
DATA = sys.argv[1] if len(sys.argv) > 1 else str(HERE.parents[2] / "datasets/menstrual/FedCycleData071012.csv")
ALPHA, SHRINK, MIN_CYCLES, MAX_SPREAD, COVERAGE = 0.1, 1.0, 3, 4.0, 0.90
WINDOWS = {"all cycles (current)": None, "last 12 cycles": 12, "last 6 cycles": 6}

df = pd.read_csv(DATA)
df["length"] = pd.to_numeric(df["LengthofCycle"], errors="coerce")
df = df.dropna(subset=["length"]).sort_values(["ClientID", "CycleNumber"])
women = {cid: g["length"].to_numpy(float) for cid, g in df.groupby("ClientID")}
women = {c: s for c, s in women.items() if len(s) > 2}
full_sd = {c: s.std(ddof=1) for c, s in women.items()}


def recency(h):
    w = (1 - ALPHA) ** np.arange(len(h))[::-1]
    return np.sum(w * h) / np.sum(w)


rows = []
for cid, s in women.items():
    for t in range(2, len(s)):
        h = s[:t]
        row = dict(woman=cid, n=len(h), actual=s[t], rec=recency(h), irregular=full_sd[cid] > 4)
        for name, w in WINDOWS.items():
            hw = h if w is None else h[-w:]
            row[name] = hw.std(ddof=1)
        rows.append(row)
rows = pd.DataFrame(rows)
order = np.random.default_rng(1).permutation(sorted(women))
rows["fold"] = rows["woman"].map({c: i % 5 for i, c in enumerate(order)})

out = []
for name in WINDOWS:
    parts = []
    for f in range(5):
        tr, te = rows[rows.fold != f], rows[rows.fold == f].copy()
        pop, typical = tr["actual"].mean(), tr[name].mean()
        for d in (tr, te):
            d["pred"] = (d["n"] * d["rec"] + SHRINK * pop) / (d["n"] + SHRINK)
            d["shown"] = (d["n"] >= MIN_CYCLES) & (d[name] <= MAX_SPREAD)
            d["sp"] = np.maximum(d[name], 0.5 * typical)
        a = tr[tr.shown]
        err = np.abs(a["actual"] - a["pred"]) / a["sp"]
        mult = np.quantile(err, COVERAGE * (1 + 1 / len(err)))
        te["lo"] = np.round(te["pred"] - mult * te["sp"])
        te["hi"] = np.round(te["pred"] + mult * te["sp"])
        parts.append(te)
    r = pd.concat(parts)
    s = r[r.shown]
    out.append(dict(rule=name, answered=r.shown.mean(), error_days=np.abs(s.actual - s.pred).mean(),
                    coverage=((s.actual >= s.lo) & (s.actual <= s.hi)).mean(), width_days=(s.hi - s.lo).mean(),
                    irregular_share_of_shown=s.irregular.mean(),
                    coverage_irregular_shown=((s.actual >= s.lo) & (s.actual <= s.hi))[s.irregular].mean()))

pd.set_option("display.width", 200)
print(f"{len(women)} women, {len(rows)} predictions. Out-of-fold, split by woman.\n")
print(pd.DataFrame(out).round(3).to_string(index=False))

print("\nThe review's scenario: one 50-day cycle in an otherwise regular 28-day history")
for extra in (0, 5, 10, 20):
    h = np.array([28.0] * 9 + [50.0] + [28.0] * extra)
    print(f"  then {extra:2d} regular cycles:", "  ".join(
        f"{n.split(' (')[0]}: {'refuses' if (h if w is None else h[-w:]).std(ddof=1) > MAX_SPREAD else 'predicts'}"
        for n, w in WINDOWS.items()))

# ---- decision: 'last 12 cycles' (same error and coverage, recovers after 12 regular cycles instead of ~40) ----
# Save the model with spread measured on the last 12 cycles. The multiplier is sized exactly as in
# 04_cycle_final_model.py: on the cases the app answers, to catch 90% of real next cycles.
if "--save" in sys.argv:
    import json
    W = "last 12 cycles"
    pop, typical = rows["actual"].mean(), rows[W].mean()
    rows["pred"] = (rows["n"] * rows["rec"] + SHRINK * pop) / (rows["n"] + SHRINK)
    a = rows[(rows.n >= MIN_CYCLES) & (rows[W] <= MAX_SPREAD)]
    err = np.abs(a["actual"] - a["pred"]) / np.maximum(a[W], 0.5 * typical)
    mult = float(np.quantile(err, COVERAGE * (1 + 1 / len(err))))
    model = dict(population_mean=round(float(pop), 3), typical_spread=round(float(typical), 3),
                 multiplier=round(mult, 3), alpha=ALPHA, shrink=SHRINK, min_cycles=MIN_CYCLES, max_spread=MAX_SPREAD,
                 spread_window=12, model_version="menstrual_recency_v2_window12",
                 trained_on="FedCycleData, 135 women, 1,358 predictions; spread from the last 12 cycles (E23)")
    path = HERE.parents[2] / "models/menstrual/cycle_model.json"
    path.write_text(json.dumps(model, indent=2))
    print("\nsaved", path, model)
