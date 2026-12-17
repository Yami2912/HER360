"""
Adaptive PCOS questions: how many questions does guaranteed early stopping save?

For each round of 5-fold cross-validation (10 rounds), the model, thresholds and answer rates are learned
on the training women only; each held-out woman then answers questions one at a time (her real answers
from the dataset) until her band is certain. Age is known from sign-up and is not counted as a question.

Compares three question orders:
  - fixed order (as in a paper form)
  - fixed order by weight (largest first)
  - adaptive: next question = the one most likely to end the questionnaire
and checks that every early stop gives exactly the full-questionnaire band.

Usage: python 12_adaptive_questions.py PCOS_data_without_infertility.xlsx
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "models" / "pcos"))
from pcos_adaptive import SYMPTOMS, _band, _score, bounds, next_question

DATA = sys.argv[1] if len(sys.argv) > 1 else str(HERE.parents[2] / "datasets/pcos/PCOS_data_without_infertility.xlsx")
data = pd.read_excel(DATA, sheet_name="Full_new")
data.columns = [c.strip() for c in data.columns]
for col in data.columns:
    data[col] = pd.to_numeric(data[col], errors="coerce")
data["Cycle_irregular"] = (data["Cycle(R/I)"] == 4).astype(int)
names = {"Age (yrs)": "age", "Cycle_irregular": "irregular_cycles", "Weight gain(Y/N)": "weight_gain",
         "hair growth(Y/N)": "excess_hair_growth", "Skin darkening (Y/N)": "skin_darkening", "Pimples(Y/N)": "pimples"}
X = data[list(names)].rename(columns=names)
X["age"] = X["age"].clip(lower=20)
X = X.fillna(X.median()).round().astype(int)          # complete answers for the simulation
y = data["PCOS (Y/N)"].astype(int).to_numpy()


def fit_model(Xtr, ytr):
    pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000))
    oof = cross_val_predict(pipe, Xtr, ytr, cv=StratifiedKFold(5, shuffle=True, random_state=5), method="predict_proba")[:, 1]
    pipe.fit(Xtr, ytr)
    sc, lr = pipe.steps[1][1], pipe.steps[2][1]
    return dict(features=list(Xtr.columns), mean=sc.mean_.tolist(), scale=sc.scale_.tolist(), coef=lr.coef_[0].tolist(),
                intercept=float(lr.intercept_[0]), fill_values=Xtr.median().tolist(), min_age=20,
                threshold_higher=float(np.quantile(oof[ytr == 1], 0.15)),
                threshold_moderate=float(np.quantile(oof[ytr == 1], 0.05)))


def ask(model, row, order_fn):
    answers = {}
    while True:
        lo, hi = bounds(model, row["age"], answers)
        if lo == hi:
            return len(answers), lo
        answers[order_fn(answers)] = int(row[order_fn(answers)])


results = []
for rep in range(10):
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=rep).split(X, y):
        m = fit_model(X.iloc[tr], y[tr])
        assert all(c > 0 for f, c in zip(m["features"], m["coef"]) if f != "age")
        rates = {s: float(X.iloc[tr][s].mean()) for s in SYMPTOMS}
        by_weight = sorted(SYMPTOMS, key=lambda s: -abs(m["coef"][m["features"].index(s)]))
        for i in te:
            row = X.iloc[i]
            full = _band(m, _score(m, {f: row[f] for f in m["features"]}))
            for name, fn in [
                ("paper order", lambda a: next(s for s in SYMPTOMS if s not in a)),
                ("by weight", lambda a: next(s for s in by_weight if s not in a)),
                ("adaptive", lambda a: next_question(m, row["age"], a, rates)[0]),
            ]:
                n, band = ask(m, row, fn)
                results.append(dict(order=name, questions=n, agrees=band == full, full_band=full, pcos=y[i]))

r = pd.DataFrame(results)
pd.set_option("display.width", 200)
print("Questions asked out of 5 (age is known from sign-up). 10 rounds x 541 held-out women per order.\n")
summary = r.groupby("order").agg(avg_questions=("questions", "mean"), stopped_early=("questions", lambda q: (q < 5).mean()),
                                 agrees_with_full=("agrees", "mean"))
summary["questions_saved"] = 1 - summary["avg_questions"] / 5
print(summary.round(3).to_string())
print("\nAdaptive order, average questions by final band:")
print(r[r.order == "adaptive"].groupby("full_band")["questions"].agg(["mean", "count"]).round(2).to_string())
print("\nAdaptive order, how many questions women needed:")
print((r[r.order == "adaptive"]["questions"].value_counts(normalize=True).sort_index() * 100).round(1).astype(str).add("%").to_string())
