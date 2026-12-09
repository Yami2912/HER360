"""
Cycle model v2: predict a woman's next cycle length from her earlier cycles.

Three predictors are compared:
  mean     - average of everything she has logged so far (the baseline)
  recency  - recent cycles count more, pulled toward the population average
  ridge    - a small regression on her last 3 cycles plus her average and spread

Each one also gets a 90% range, and we test when the app should refuse to predict.
Everything is split by woman: nobody is in both the training and the test part.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[2]          # HER360-Healthcare-ML
import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV

DATA = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "datasets/menstrual/FedCycleData071012.csv")
OUT = str(HERE.parent) + "/"   # writes cycle_results_v2.csv next to this script
COVERAGE = 0.90
MIN_HISTORY = 2          # we need at least 2 earlier cycles to predict the 3rd
HIGH_SPREAD = 4.0        # a woman whose cycle lengths vary by more than this (std, days) counts as irregular
rng = np.random.default_rng(42)


def load_cycles(path):
    df = pd.read_csv(path)
    df["length"] = pd.to_numeric(df["LengthofCycle"], errors="coerce")
    df = df.dropna(subset=["length"]).sort_values(["ClientID", "CycleNumber"])
    women = {cid: g["length"].to_numpy(float) for cid, g in df.groupby("ClientID")}
    return {cid: s for cid, s in women.items() if len(s) > MIN_HISTORY}


def recency_average(history, alpha=0.1):
    weights = (1 - alpha) ** np.arange(len(history))[::-1]
    return np.sum(weights * history) / np.sum(weights)


def build_rows(women):
    """One row per prediction: what we knew at that point, and what actually happened next."""
    rows = []
    for cid, s in women.items():
        for t in range(MIN_HISTORY, len(s)):
            h = s[:t]
            last = lambda k: h[-k] if len(h) >= k else h.mean()
            rows.append(dict(
                woman=cid, n_history=len(h), actual=s[t],
                last1=last(1), last2=last(2), last3=last(3),
                hist_mean=h.mean(), hist_sd=h.std(ddof=1), recency=recency_average(h),
            ))
    return pd.DataFrame(rows)


FEATURES = ["last1", "last2", "last3", "hist_mean", "hist_sd", "n_history"]


def predict_all(fit_rows, rows):
    """Return the three predictions for `rows`, learning anything needed from `fit_rows` only."""
    population_mean = fit_rows["actual"].mean()
    shrink = 1.0                                    # how many 'pretend cycles' of population average to add
    n = rows["n_history"]
    ridge = RidgeCV(alphas=[0.1, 1, 10, 100]).fit(fit_rows[FEATURES], fit_rows["actual"])
    return pd.DataFrame({
        "mean": rows["hist_mean"].to_numpy(),
        "recency": ((n * rows["recency"] + shrink * population_mean) / (n + shrink)).to_numpy(),
        "ridge": ridge.predict(rows[FEATURES]),
    }, index=rows.index)


def spread_for(rows, typical_sd):
    """How wide to make the range for this woman: her own variation, but never tiny."""
    return np.maximum(rows["hist_sd"].to_numpy(), 0.5 * typical_sd)


women = load_cycles(DATA)
rows = build_rows(women)
full_sd = {cid: s.std(ddof=1) for cid, s in women.items()}
rows["irregular_woman"] = rows["woman"].map(lambda c: full_sd[c] > HIGH_SPREAD)
print(f"{len(women)} women, {len(rows)} predictions to make")

# our own seeded fold assignment, so the split is the same on every machine and library version
shuffled_women = np.random.default_rng(1).permutation(sorted(women))
fold_of = {cid: i % 5 for i, cid in enumerate(shuffled_women)}
rows["fold"] = rows["woman"].map(fold_of)

results = []
for fold in range(5):
    train, test = rows[rows["fold"] != fold], rows[rows["fold"] == fold].copy()

    # part of the training women teach the models, the rest are used to size the ranges
    train_women = rng.permutation(train["woman"].unique())
    cut = int(len(train_women) * 0.7)
    fit = train[train["woman"].isin(train_women[:cut])]
    calib = train[train["woman"].isin(train_women[cut:])]
    typical_sd = fit["hist_sd"].mean()

    calib_pred = predict_all(fit, calib)
    test_pred = predict_all(fit, test)
    for method in ["mean", "recency", "ridge"]:
        # range = prediction +/- (multiplier x her spread); the multiplier is set so that
        # about 90% of the calibration women's real next cycles fall inside
        errors = np.abs(calib["actual"] - calib_pred[method]) / spread_for(calib, typical_sd)
        multiplier = np.quantile(errors, COVERAGE * (1 + 1 / len(errors)))
        half_width = multiplier * spread_for(test, typical_sd)
        test[f"{method}_pred"] = test_pred[method]
        test[f"{method}_low"] = test_pred[method] - half_width
        test[f"{method}_high"] = test_pred[method] + half_width
    test["fold"] = fold
    results.append(test)

results = pd.concat(results)
methods = ["mean", "recency", "ridge"]

print("\n--- 1. Average error in days (lower is better) ---")
table = pd.DataFrame({m: [np.abs(results["actual"] - results[f"{m}_pred"]).mean()] for m in methods}, index=["all"])
bins = pd.cut(results["n_history"], [1, 3, 6, 10, 100], labels=["2-3", "4-6", "7-10", "11+"])
for label in ["2-3", "4-6", "7-10", "11+"]:
    part = results[bins == label]
    table.loc[f"{label} past cycles"] = [np.abs(part["actual"] - part[f"{m}_pred"]).mean() for m in methods]
print(table.round(3).to_string())
fold_error = results.assign(e=np.abs(results["actual"] - results["ridge_pred"])).groupby("fold")["e"].mean()
print("ridge error per fold:", fold_error.round(2).tolist())

print("\n--- 2. 90% ranges: how often the real cycle fell inside, and how wide ---")
lines = []
for m in methods:
    inside = (results["actual"] >= results[f"{m}_low"]) & (results["actual"] <= results[f"{m}_high"])
    width = results[f"{m}_high"] - results[f"{m}_low"]
    for name, mask in [("everyone", slice(None)), ("regular women", ~results["irregular_woman"]), ("irregular women", results["irregular_woman"])]:
        lines.append((m, name, inside[mask].mean(), width[mask].mean()))
print(pd.DataFrame(lines, columns=["method", "group", "coverage", "width_days"]).round(3).to_string(index=False))

print("\n--- 3. When should the app refuse to predict? (ridge ranges) ---")
policies = {
    "always predict": results["n_history"] >= 2,
    "need 3+ past cycles": results["n_history"] >= 3,
    "need 3+ cycles and spread <= 4 days": (results["n_history"] >= 3) & (results["hist_sd"] <= 4),
    "need 4+ cycles and spread <= 3 days": (results["n_history"] >= 4) & (results["hist_sd"] <= 3),
}
rule_rows = []
for name, shown in policies.items():
    part = results[shown]
    inside = (part["actual"] >= part["ridge_low"]) & (part["actual"] <= part["ridge_high"])
    rule_rows.append((name, shown.mean(), np.abs(part["actual"] - part["ridge_pred"]).mean(),
                      inside.mean(), (part["ridge_high"] - part["ridge_low"]).mean(),
                      part["irregular_woman"].mean()))
print(pd.DataFrame(rule_rows, columns=["rule", "share_shown", "error_days", "coverage", "width_days", "share_irregular_shown"]).round(3).to_string(index=False))

results.to_csv(OUT + "cycle_results_v2.csv", index=False)
