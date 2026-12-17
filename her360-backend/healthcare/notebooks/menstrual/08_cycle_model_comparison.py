"""
Cycle model comparison: is our chosen model (recency-weighted average pulled toward the
population mean) the right pick, compared with the other eligible models?

Models compared, simplest first:
  last_cycle   - repeat her last cycle (what many apps do)
  mean         - average of all her logged cycles
  median       - median of her logged cycles
  recency      - CHOSEN: recency-weighted average, pulled toward the population mean
  ridge        - linear regression on last 3 cycles, her mean, spread, history length
  random_forest, gradient_boosting - tree ensembles on the same inputs
  mlp          - small neural network on the same inputs
  gru          - recurrent neural network (deep learning) reading her cycle sequence

Same evaluation for all: 5 folds split by woman (our own seeded split, as in 03_cycle_model_v2.py),
inside each training part 70% of women fit the model and 30% size the 90% range.

Usage (Colab or local):  python 08_cycle_model_comparison.py FedCycleData071012.csv [output_folder]
"""
import sys
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import RidgeCV
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

DATA = sys.argv[1] if len(sys.argv) > 1 else "FedCycleData071012.csv"
OUT = sys.argv[2] if len(sys.argv) > 2 else "."
COVERAGE, MIN_HISTORY, HIGH_SPREAD = 0.90, 2, 4.0
MIN_CYCLES, MAX_SPREAD = 3, 4.0          # the refusal rule the app uses
ALPHA, SHRINK, SEQ_LEN = 0.1, 1.0, 10
FEATURES = ["last1", "last2", "last3", "hist_mean", "hist_sd", "n_history"]

try:
    import torch
    HAVE_TORCH = True
except ImportError:
    HAVE_TORCH = False
    print("PyTorch not installed: the GRU is skipped")


def load_cycles(path):
    df = pd.read_csv(path)
    df["length"] = pd.to_numeric(df["LengthofCycle"], errors="coerce")
    df = df.dropna(subset=["length"]).sort_values(["ClientID", "CycleNumber"])
    women = {cid: g["length"].to_numpy(float) for cid, g in df.groupby("ClientID")}
    return {cid: s for cid, s in women.items() if len(s) > MIN_HISTORY}


def recency_average(h):
    w = (1 - ALPHA) ** np.arange(len(h))[::-1]
    return np.sum(w * h) / np.sum(w)


def build_rows(women):
    rows, seqs = [], []
    for cid, s in women.items():
        for t in range(MIN_HISTORY, len(s)):
            h = s[:t]
            last = lambda k: h[-k] if len(h) >= k else h.mean()
            rows.append(dict(woman=cid, n_history=len(h), actual=s[t], last1=last(1), last2=last(2),
                             last3=last(3), hist_mean=h.mean(), hist_median=np.median(h),
                             hist_sd=h.std(ddof=1), recency=recency_average(h)))
            seqs.append(h[-SEQ_LEN:])
    return pd.DataFrame(rows), seqs


# ---------- the deep-learning model ----------
def pad(seqs, idx, centre, scale):
    x = np.zeros((len(idx), SEQ_LEN, 2), dtype=np.float32)      # value, "is real cycle" flag
    for j, i in enumerate(idx):
        s = (seqs[i] - centre) / scale
        x[j, SEQ_LEN - len(s):, 0] = s
        x[j, SEQ_LEN - len(s):, 1] = 1.0
    return torch.tensor(x)


def gru_fit_predict(rows, seqs, fit_idx, pred_idx_list, seed=0):
    """GRU reads her last cycles and predicts how far the next one is from her average."""
    torch.manual_seed(seed)
    centre, scale = rows.loc[fit_idx, "actual"].mean(), rows.loc[fit_idx, "actual"].std()

    class Net(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.gru = torch.nn.GRU(2, 16, batch_first=True)
            self.head = torch.nn.Linear(16, 1)

        def forward(self, x):
            return self.head(self.gru(x)[1][-1]).squeeze(-1)

    net = Net()
    opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-4)
    x = pad(seqs, fit_idx, centre, scale)
    y = torch.tensor(((rows.loc[fit_idx, "actual"] - rows.loc[fit_idx, "hist_mean"]) / scale).to_numpy(np.float32))
    for _ in range(150):                                         # full-batch training, small data
        opt.zero_grad()
        loss = torch.nn.functional.huber_loss(net(x), y)
        loss.backward()
        opt.step()
    net.eval()
    out = []
    with torch.no_grad():
        for idx in pred_idx_list:
            out.append(rows.loc[idx, "hist_mean"].to_numpy() + net(pad(seqs, idx, centre, scale)).numpy() * scale)
    return out


# ---------- all models: learn from `fit`, predict for each frame in `targets` ----------
def predict_all(rows, seqs, fit, targets):
    pop = fit["actual"].mean()
    preds = [dict() for _ in targets]
    for d, t in zip(preds, targets):
        n = t["n_history"]
        d["last_cycle"] = t["last1"].to_numpy()
        d["mean"] = t["hist_mean"].to_numpy()
        d["median"] = t["hist_median"].to_numpy()
        d["recency"] = ((n * t["recency"] + SHRINK * pop) / (n + SHRINK)).to_numpy()
    learners = {
        "ridge": RidgeCV(alphas=[0.1, 1, 10, 100]),
        "random_forest": RandomForestRegressor(300, min_samples_leaf=10, random_state=0, n_jobs=-1),
        "gradient_boosting": HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=200, random_state=0),
        "mlp": make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(32, 16), alpha=1e-2, max_iter=2000,
                                                            early_stopping=True, random_state=0)),
    }
    for name, model in learners.items():
        model.fit(fit[FEATURES], fit["actual"])
        for d, t in zip(preds, targets):
            d[name] = model.predict(t[FEATURES])
    if HAVE_TORCH:
        for d, p in zip(preds, gru_fit_predict(rows, seqs, fit.index, [t.index for t in targets])):
            d["gru"] = p
    return [pd.DataFrame(d, index=t.index) for d, t in zip(preds, targets)]


def spread_for(t, typical):
    return np.maximum(t["hist_sd"].to_numpy(), 0.5 * typical)


women = load_cycles(DATA)
rows, seqs = build_rows(women)
full_sd = {cid: s.std(ddof=1) for cid, s in women.items()}
rows["irregular_woman"] = rows["woman"].map(lambda c: full_sd[c] > HIGH_SPREAD)
shuffled = np.random.default_rng(1).permutation(sorted(women))
rows["fold"] = rows["woman"].map({cid: i % 5 for i, cid in enumerate(shuffled)})
rng = np.random.default_rng(42)
print(f"{len(women)} women, {len(rows)} predictions")

results = []
for fold in range(5):
    train, test = rows[rows.fold != fold], rows[rows.fold == fold].copy()
    tw = rng.permutation(train["woman"].unique())
    cut = int(len(tw) * 0.7)
    fit, calib = train[train.woman.isin(tw[:cut])], train[train.woman.isin(tw[cut:])]
    typical = fit["hist_sd"].mean()
    calib_pred, test_pred = predict_all(rows, seqs, fit, [calib, test])
    for m in test_pred.columns:
        err = np.abs(calib["actual"] - calib_pred[m]) / spread_for(calib, typical)
        mult = np.quantile(err, min(1.0, COVERAGE * (1 + 1 / len(err))))
        hw = mult * spread_for(test, typical)
        test[f"{m}_pred"], test[f"{m}_low"], test[f"{m}_high"] = test_pred[m], test_pred[m] - hw, test_pred[m] + hw
    results.append(test)
results = pd.concat(results)
methods = [c[:-5] for c in results.columns if c.endswith("_pred")]
answered = (results.n_history >= MIN_CYCLES) & (results.hist_sd <= MAX_SPREAD)


def woman_bootstrap(diff, women_col, n=2000, seed=0):
    """95% interval for the average difference, resampling whole women."""
    per = pd.DataFrame({"d": diff, "w": women_col}).groupby("w")["d"].agg(["sum", "count"])
    r = np.random.default_rng(seed)
    draws = []
    for _ in range(n):
        s = per.iloc[r.integers(0, len(per), len(per))]
        draws.append(s["sum"].sum() / s["count"].sum())
    return np.percentile(draws, [2.5, 97.5])


summary = []
for m in methods:
    e = np.abs(results.actual - results[f"{m}_pred"])
    inside = (results.actual >= results[f"{m}_low"]) & (results.actual <= results[f"{m}_high"])
    width = results[f"{m}_high"] - results[f"{m}_low"]
    diff = e - np.abs(results.actual - results["recency_pred"])
    lo, hi = woman_bootstrap(diff.to_numpy(), results.woman.to_numpy())
    per_woman = diff.groupby(results.woman).mean()
    summary.append(dict(
        model=m, error_all=e.mean(), error_2_3_cycles=e[results.n_history <= 3].mean(),
        error_11plus=e[results.n_history >= 11].mean(), error_answered=e[answered].mean(),
        coverage_answered=inside[answered].mean(), width_answered=width[answered].mean(),
        coverage_irregular=inside[results.irregular_woman].mean(),
        vs_chosen=diff.mean(), vs_chosen_ci_low=lo, vs_chosen_ci_high=hi,
        women_where_better_than_chosen=(per_woman < 0).mean()))
summary = pd.DataFrame(summary).sort_values("error_answered")
pd.set_option("display.width", 200)
print("\nError in days (lower is better). 'answered' = cases the app answers (3+ cycles, spread <= 4 days).")
print("vs_chosen = this model's error minus the chosen model's; negative means better. CI resamples whole women.\n")
print(summary.round(3).to_string(index=False))
summary.round(4).to_csv(f"{OUT}/cycle_model_comparison.csv", index=False)
