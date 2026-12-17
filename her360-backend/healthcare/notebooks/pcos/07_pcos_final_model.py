"""
PCOS step 3: train the final 10-question model, save it, and explain it.

Explanations: for logistic regression the exact SHAP value of a feature is
coefficient x (how far the answer is from the average answer, in standardised units),
so we compute it directly. Same numbers the shap package gives for a linear model.
Saves pcos_model.json (plain numbers, no pickle) which pcos_predictor.py reads.
"""
import json
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[2]          # HER360-Healthcare-ML

PATH = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "datasets/pcos/PCOS_data_without_infertility.xlsx")
OUT = str(HERE.parent) + "/"
HIGH_RECALL, LOW_RECALL = 0.85, 0.95
MIN_AGE = 20

data = pd.read_excel(PATH, sheet_name="Full_new")
data.columns = [c.strip() for c in data.columns]
for col in data.columns:
    data[col] = pd.to_numeric(data[col], errors="coerce")
data["Cycle_irregular"] = (data["Cycle(R/I)"] == 4).astype(int)
y = data["PCOS (Y/N)"].astype(int).to_numpy()

names = {"Age (yrs)": "age", "BMI": "bmi", "Cycle_irregular": "irregular_cycles", "Weight gain(Y/N)": "weight_gain",
         "hair growth(Y/N)": "excess_hair_growth", "Skin darkening (Y/N)": "skin_darkening", "Hair loss(Y/N)": "hair_loss",
         "Pimples(Y/N)": "pimples", "Fast food (Y/N)": "fast_food", "Reg.Exercise(Y/N)": "regular_exercise"}
X = data[list(names)].rename(columns=names)
X["age"] = X["age"].clip(lower=MIN_AGE)

pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000))
honest = cross_val_predict(pipe, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=5), method="predict_proba")[:, 1]
t_high = float(np.quantile(honest[y == 1], 1 - HIGH_RECALL))
t_low = float(np.quantile(honest[y == 1], 1 - LOW_RECALL))

pipe.fit(X, y)
imputer, scaler, lr = pipe.steps[0][1], pipe.steps[1][1], pipe.steps[2][1]
model = dict(features=list(X.columns), fill_values=imputer.statistics_.tolist(), mean=scaler.mean_.tolist(),
             scale=scaler.scale_.tolist(), coef=lr.coef_[0].tolist(), intercept=float(lr.intercept_[0]),
             threshold_higher=t_high, threshold_moderate=t_low, min_age=MIN_AGE,
             trained_on="PCOS 541-patient dataset, 10 self-reportable questions")
# SUPERSEDED by 10_pcos_6q_final_model.py (6 questions). Saved under a separate name so it never
# overwrites the live models/pcos/pcos_model.json.
json.dump(model, open(OUT + "pcos_model_10q_superseded.json", "w"), indent=2)
print(f"thresholds: higher >= {t_high:.3f}, moderate >= {t_low:.3f}")

# global importance: average size of each feature's push on the score (log-odds)
z = (SimpleImputer(strategy="median").fit_transform(X) - scaler.mean_) / scaler.scale_
push = z * lr.coef_[0]
imp = pd.DataFrame({"feature": X.columns, "coef": lr.coef_[0].round(2), "avg_push": np.abs(push).mean(axis=0).round(3)})
print("\nWhich questions matter most (bigger avg_push = bigger role):")
print(imp.sort_values("avg_push", ascending=False).to_string(index=False))
imp.to_csv(OUT + "pcos_feature_importance.csv", index=False)
