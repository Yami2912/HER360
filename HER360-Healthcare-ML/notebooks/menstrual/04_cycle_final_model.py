"""
Cycle model, final step: turn the tested method into a small saved model.

Run 03_cycle_model_v2.py first: it writes cycle_results_v2.csv, which holds a prediction
for every woman at every point in time, made by a model that had never seen her.
We use those honest predictions to learn how wide the range should be.

The saved model is just a few numbers (cycle_model.json). cycle_predictor.py uses them.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[2]          # HER360-Healthcare-ML
import json
import numpy as np
import pandas as pd

FOLDER = str(HERE.parent) + "/"   # cycle_results_v2.csv from script 03
COVERAGE = 0.90
MIN_CYCLES = 3        # refuse if she has logged fewer cycles than this
MAX_SPREAD = 4.0      # refuse if her cycle lengths vary more than this (std, days)
ALPHA = 0.1           # how fast older cycles lose weight in the recency average
SHRINK = 1.0          # pretend extra cycles of the population average

r = pd.read_csv(FOLDER + "cycle_results_v2.csv")

population_mean = r["actual"].mean()
typical_spread = r["hist_sd"].mean()
floor = 0.5 * typical_spread

# the range only matters for the cases the app will actually answer, so learn it from those
answered = (r["n_history"] >= MIN_CYCLES) & (r["hist_sd"] <= MAX_SPREAD)
r = r[answered]

# how many "spreads" either side of the prediction do we need to catch 90% of real cycles?
miss_in_spreads = np.abs(r["actual"] - r["recency_pred"]) / np.maximum(r["hist_sd"], floor)
multiplier = np.quantile(miss_in_spreads, COVERAGE * (1 + 1 / len(miss_in_spreads)))

model = dict(
    population_mean=round(float(population_mean), 3),
    typical_spread=round(float(typical_spread), 3),
    multiplier=round(float(multiplier), 3),
    alpha=ALPHA, shrink=SHRINK, min_cycles=MIN_CYCLES, max_spread=MAX_SPREAD,
    trained_on="FedCycleData, 135 women, 1,358 out-of-fold predictions",
)
# SUPERSEDED: the live model is now made by 13_cycle_spread_window.py (spread from the last 12 cycles).
# This script keeps its original v1 result under a separate name so it never overwrites the live model.
json.dump(model, open(FOLDER + "cycle_model_v1_superseded.json", "w"), indent=2)
print("saved:", model)

# --- check: run the saved model the way the app would, on every woman's history ---
import importlib.util
spec = importlib.util.spec_from_file_location("cycle_predictor", str(ROOT / "models/menstrual/cycle_predictor.py"))
predictor = importlib.util.module_from_spec(spec); spec.loader.exec_module(predictor)

df = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else ROOT / "datasets/menstrual/FedCycleData071012.csv")
df["length"] = pd.to_numeric(df["LengthofCycle"], errors="coerce")
df = df.dropna(subset=["length"]).sort_values(["ClientID", "CycleNumber"])
shown, inside, errors = 0, 0, []
total = 0
for _, g in df.groupby("ClientID"):
    s = g["length"].to_numpy(float)
    for t in range(2, len(s)):
        total += 1
        out = predictor.predict_next_cycle(s[:t], model=model)
        if out["abstain"]:
            continue
        shown += 1
        inside += out["range_low_days"] <= s[t] <= out["range_high_days"]
        errors.append(abs(out["predicted_cycle_length_days"] - s[t]))
print(f"\napp check: answered {shown}/{total} ({shown/total:.1%}), "
      f"error {np.mean(errors):.2f} days, range contained the real cycle {inside/shown:.1%} of the time")
print("(this check reuses the data the range was sized on, so treat it as a wiring test, not new evidence)")
