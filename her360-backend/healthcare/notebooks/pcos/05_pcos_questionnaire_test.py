"""
PCOS step 1: can we ask fewer, more suitable questions without losing accuracy?

We compare three versions of the questionnaire, always with the same simple model
(Logistic Regression) and the same train/test splits, so the only thing that changes
is which questions are asked:

  full        - all 15 self-reportable inputs
  teen_safe   - drops years married, ever pregnant, number of abortions
  short       - teen_safe, minus weight and height (BMI already covers them)
"""
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[2]          # HER360-Healthcare-ML

PATH = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "datasets/pcos/PCOS_data_without_infertility.xlsx")
OUT = str(HERE.parent) + "/"
RECALL_TARGET = 0.85

data = pd.read_excel(PATH, sheet_name="Full_new")
data.columns = [c.strip() for c in data.columns]
for col in data.columns:
    data[col] = pd.to_numeric(data[col], errors="coerce")
data["Cycle_irregular"] = (data["Cycle(R/I)"] == 4).astype(int)   # 2 = regular, 4 = irregular in this file
y = data["PCOS (Y/N)"].astype(int).to_numpy()

sensitive = ["Marraige Status (Yrs)", "Pregnant(Y/N)", "No. of aborptions"]
full = ["Age (yrs)", "Weight (Kg)", "Height(Cm)", "BMI", "Cycle_irregular",
        "Weight gain(Y/N)", "hair growth(Y/N)", "Skin darkening (Y/N)", "Hair loss(Y/N)",
        "Pimples(Y/N)", "Fast food (Y/N)", "Reg.Exercise(Y/N)"] + sensitive
teen_safe = [c for c in full if c not in sensitive]
short = [c for c in teen_safe if c not in ["Weight (Kg)", "Height(Cm)"]]
versions = {"full": full, "teen_safe": teen_safe, "short": short}
print({name: len(cols) for name, cols in versions.items()}, "questions/measurements")


def new_model():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                         LogisticRegression(max_iter=2000, class_weight="balanced"))


def false_alarm_rate_at_recall(model, X_train, y_train, X_test, y_test):
    """Pick the alert threshold from honest (out-of-fold) training scores, then test it on unseen patients."""
    honest = cross_val_predict(model, X_train, y_train, cv=StratifiedKFold(5, shuffle=True, random_state=5),
                               method="predict_proba")[:, 1]
    threshold = np.quantile(honest[y_train == 1], 1 - RECALL_TARGET)
    model.fit(X_train, y_train)
    flagged = model.predict_proba(X_test)[:, 1] >= threshold
    recall = flagged[y_test == 1].mean()
    false_alarms = flagged[y_test == 0].mean()
    return recall, false_alarms


splitter = RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=1)
scores = {name: {"auc": [], "recall": [], "false_alarms": []} for name in versions}
for train, test in splitter.split(data, y):
    for name, cols in versions.items():
        X = data[cols]
        model = new_model().fit(X.iloc[train], y[train])
        scores[name]["auc"].append(roc_auc_score(y[test], model.predict_proba(X.iloc[test])[:, 1]))
        recall, false_alarms = false_alarm_rate_at_recall(new_model(), X.iloc[train], y[train], X.iloc[test], y[test])
        scores[name]["recall"].append(recall)
        scores[name]["false_alarms"].append(false_alarms)

print(f"\n--- Same model, different questionnaires ({splitter.get_n_splits()} test rounds) ---")
table = pd.DataFrame({
    name: dict(questions=len(versions[name]), AUC=np.mean(s["auc"]), AUC_sd=np.std(s["auc"]),
               recall=np.mean(s["recall"]), healthy_flagged=np.mean(s["false_alarms"]))
    for name, s in scores.items()}).T
print(table.round(3).to_string())

print("\n--- Is the shorter form really different from the full one? (same test rounds, paired) ---")
for name in ["teen_safe", "short"]:
    diff = np.array(scores[name]["auc"]) - np.array(scores["full"]["auc"])
    print(f"{name:10s} minus full: average AUC change {diff.mean():+.4f}, "
          f"as good or better in {np.mean(diff >= 0):.0%} of rounds, middle 95% of rounds {np.percentile(diff, 2.5):+.3f} to {np.percentile(diff, 97.5):+.3f}")

# which answers matter most in the teen-safe version (model weights; fit on all data, descriptive only)
final = new_model().fit(data[teen_safe], y)
weights = pd.Series(final[-1].coef_[0], index=teen_safe).sort_values(key=np.abs, ascending=False)
print("\nTeen-safe model: weight of each answer (bigger = pushes risk up more; inputs are standardised)")
print(weights.round(2).to_string())

table.to_csv(OUT + "pcos_questionnaire_test.csv")
