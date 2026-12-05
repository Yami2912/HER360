"""
PCOS final model (v2): 6 self-reportable questions.

Why 6 (see findings log E13-E16 and pcos_model_comparison.csv):
  - Fast food and regular exercise were dropped: exercise RAISED predicted risk in all 11 models compared,
    which points to reverse causation in this hospital sample (diagnosed patients told to exercise).
  - BMI and hair loss were dropped: in logistic regression they pushed risk in the clinically wrong direction.
  - The 6-question model keeps the same AUC as the 10-question one (about 0.880) with no wrong-direction effects.
Age is kept. NOTE: its effect (younger = higher risk) reflects who attends this hospital clinic, and the data
has nobody under 20, so ages 16-19 are scored as 20.

Usage:  python 10_pcos_6q_final_model.py PCOS_data_without_infertility.xlsx [output_folder]
Saves pcos_model.json (plain numbers, no pickle) for models/pcos/pcos_predictor.py.
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = pathlib.Path(__file__).resolve()
DATA = sys.argv[1] if len(sys.argv) > 1 else str(HERE.parents[2] / "datasets/pcos/PCOS_data_without_infertility.xlsx")
OUT = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else HERE.parents[2] / "models/pcos"
HIGH_RECALL, LOW_RECALL = 0.85, 0.95      # 'higher' band catches 85% of PCOS cases, 'moderate' and above 95%
MIN_AGE = 20

data = pd.read_excel(DATA, sheet_name="Full_new")
data.columns = [c.strip() for c in data.columns]
for col in data.columns:
    data[col] = pd.to_numeric(data[col], errors="coerce")
data["Cycle_irregular"] = (data["Cycle(R/I)"] == 4).astype(int)
y = data["PCOS (Y/N)"].astype(int).to_numpy()

names = {"Age (yrs)": "age", "Cycle_irregular": "irregular_cycles", "Weight gain(Y/N)": "weight_gain",
         "hair growth(Y/N)": "excess_hair_growth", "Skin darkening (Y/N)": "skin_darkening", "Pimples(Y/N)": "pimples"}
X = data[list(names)].rename(columns=names)
X["age"] = X["age"].clip(lower=MIN_AGE)

pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000))

# honest (out-of-fold) scores: thresholds and the reported AUC come from people the model never saw
honest = cross_val_predict(pipe, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=5), method="predict_proba")[:, 1]
t_high = float(np.quantile(honest[y == 1], 1 - HIGH_RECALL))
t_mod = float(np.quantile(honest[y == 1], 1 - LOW_RECALL))
auc = roc_auc_score(y, honest)

pipe.fit(X, y)
imputer, scaler, lr = pipe.steps[0][1], pipe.steps[1][1], pipe.steps[2][1]
coef = lr.coef_[0]
expected_up = ["irregular_cycles", "weight_gain", "excess_hair_growth", "skin_darkening", "pimples"]
wrong = [f for f, c in zip(X.columns, coef) if f in expected_up and c <= 0]
assert not wrong, f"wrong-direction effect(s): {wrong}"      # the reason this model exists

model = dict(
    model_version="pcos_lr_6q_v2",
    features=list(X.columns), fill_values=imputer.statistics_.tolist(),
    mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist(),
    coef=coef.tolist(), intercept=float(lr.intercept_[0]),
    threshold_higher=t_high, threshold_moderate=t_mod, min_age=MIN_AGE,
    out_of_fold_auc=round(float(auc), 3),
    answer_rates={c: round(float(X[c].mean()), 3) for c in X.columns if c != "age"},   # for adaptive question order
    trained_on="PCOS 541-patient dataset (Kerala hospitals), 6 self-reportable questions",
    notes=["Screening hint only, not a diagnosis.",
           "Age effect reflects the hospital sample; no one under 20 in the data, so ages under 20 are scored as 20.",
           "Probabilities come from a sample where 32.7% have PCOS: show the band, never the number."],
)
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "pcos_model.json").write_text(json.dumps(model, indent=2))

print(f"out-of-fold AUC {auc:.3f}")
print(f"thresholds: higher >= {t_high:.3f} (catches {HIGH_RECALL:.0%} of PCOS), moderate >= {t_mod:.3f} ({LOW_RECALL:.0%})")
healthy = honest[y == 0]
print(f"healthy users flagged 'higher': {(healthy >= t_high).mean():.1%}; 'moderate' or above: {(healthy >= t_mod).mean():.1%}")
print("weights:", dict(zip(X.columns, coef.round(2))))
print("saved", OUT / "pcos_model.json")
