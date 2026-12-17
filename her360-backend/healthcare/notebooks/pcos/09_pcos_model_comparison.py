"""
PCOS model comparison: is Logistic Regression the right pick among the eligible models?

Every model gets the same 10 self-reportable questions, the same preprocessing
(median fill + scaling, fitted inside each training fold) and the same splits
(stratified 5-fold, repeated 10 times with seeds 0-9).

Judged on four things, because a screening app needs all four:
  1. AUC                       - how well it ranks PCOS above non-PCOS
  2. healthy users flagged     - false alarms when the threshold catches 85% of PCOS cases
  3. Brier score               - are the probabilities honest (lower is better)
  4. sensible directions       - does saying "yes" to a symptom raise the risk, as it should?
                                 A model that says "hair loss lowers your risk" cannot be explained to users.

It also tests an 8-question form without the two lifestyle questions (fast food, exercise),
because in this hospital sample those may reflect advice given after diagnosis.

Usage:  python 09_pcos_model_comparison.py PCOS_data_without_infertility.xlsx [output_folder]
"""
import sys
import warnings
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier

warnings.filterwarnings("ignore")
PATH = sys.argv[1] if len(sys.argv) > 1 else "PCOS_data_without_infertility.xlsx"
OUT = sys.argv[2] if len(sys.argv) > 2 else "."
RECALL, REPEATS, MIN_AGE = 0.85, 10, 20

data = pd.read_excel(PATH, sheet_name="Full_new")
data.columns = [c.strip() for c in data.columns]
for col in data.columns:
    data[col] = pd.to_numeric(data[col], errors="coerce")
data["Cycle_irregular"] = (data["Cycle(R/I)"] == 4).astype(int)
y = data["PCOS (Y/N)"].astype(int).to_numpy()
names = {"Age (yrs)": "age", "BMI": "bmi", "Cycle_irregular": "irregular_cycles", "Weight gain(Y/N)": "weight_gain",
         "hair growth(Y/N)": "excess_hair_growth", "Skin darkening (Y/N)": "skin_darkening", "Hair loss(Y/N)": "hair_loss",
         "Pimples(Y/N)": "pimples", "Fast food (Y/N)": "fast_food", "Reg.Exercise(Y/N)": "regular_exercise"}
X10 = data[list(names)].rename(columns=names)
X10["age"] = X10["age"].clip(lower=MIN_AGE)
QUESTION_SETS = {"10 questions": X10, "8 questions (no lifestyle)": X10.drop(columns=["fast_food", "regular_exercise"])}

# direction a "yes" (or a higher value) should push the risk, from the clinical picture of PCOS
EXPECTED_UP = ["bmi", "irregular_cycles", "weight_gain", "excess_hair_growth", "skin_darkening", "hair_loss", "pimples"]

MODELS = {
    "logistic_regression (chosen)": LogisticRegression(max_iter=2000),
    "decision_tree": DecisionTreeClassifier(max_depth=4, min_samples_leaf=10, random_state=0),
    "random_forest": RandomForestClassifier(500, min_samples_leaf=5, random_state=0, n_jobs=-1),
    "extra_trees": ExtraTreesClassifier(500, min_samples_leaf=5, random_state=0, n_jobs=-1),
    "gradient_boosting": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, random_state=0),
    "svm_rbf": SVC(probability=True, random_state=0),
    "knn": KNeighborsClassifier(25),
    "naive_bayes": GaussianNB(),
    "mlp_neural_net": MLPClassifier(hidden_layer_sizes=(32, 16), alpha=1e-2, max_iter=2000, early_stopping=True, random_state=0),
}
try:
    from xgboost import XGBClassifier
    MODELS["xgboost"] = XGBClassifier(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                                      eval_metric="logloss", random_state=0, verbosity=0)
except ImportError:
    print("xgboost not installed: skipped")
try:
    from lightgbm import LGBMClassifier
    MODELS["lightgbm"] = LGBMClassifier(n_estimators=300, max_depth=3, learning_rate=0.05, random_state=0, verbose=-1)
except ImportError:
    print("lightgbm not installed: skipped")


def pipeline(model):
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), clone(model))


def directions(model, X):
    """Average change in predicted risk when each answer goes from 'no' to 'yes' (BMI: 22 to 30)."""
    fitted = pipeline(model).fit(X, y)
    out = {}
    for f in X.columns:
        if f == "age":
            continue
        lo, hi = X.copy(), X.copy()
        lo[f], hi[f] = (22, 30) if f == "bmi" else (0, 1)
        out[f] = fitted.predict_proba(hi)[:, 1].mean() - fitted.predict_proba(lo)[:, 1].mean()
    return out


rows, per_round = [], []
for set_name, X in QUESTION_SETS.items():
    for name, model in MODELS.items():
        aucs, flagged, briers = [], [], []
        for rep in range(REPEATS):
            oof = np.zeros(len(y))
            for tr, te in StratifiedKFold(5, shuffle=True, random_state=rep).split(X, y):
                oof[te] = pipeline(model).fit(X.iloc[tr], y[tr]).predict_proba(X.iloc[te])[:, 1]
            threshold = np.quantile(oof[y == 1], 1 - RECALL)          # out-of-fold, as fixed in E5
            aucs.append(roc_auc_score(y, oof))
            flagged.append((oof[y == 0] >= threshold).mean())
            briers.append(brier_score_loss(y, oof))
            per_round.append(dict(question_set=set_name, model=name, round=rep, auc=aucs[-1]))
        d = directions(model, X)
        wrong = [f for f in EXPECTED_UP if f in d and d[f] < -0.005]
        rows.append(dict(question_set=set_name, model=name, auc=np.mean(aucs), auc_sd=np.std(aucs),
                         healthy_flagged_at_85_recall=np.mean(flagged), brier=np.mean(briers),
                         wrong_direction=", ".join(wrong) or "none",
                         exercise_effect=d.get("regular_exercise", np.nan)))
        print(f"done: {set_name:28s} {name}")

table = pd.DataFrame(rows)
rounds = pd.DataFrame(per_round)
base = rounds[rounds.model == "logistic_regression (chosen)"].set_index(["question_set", "round"])["auc"]
paired = rounds.set_index(["question_set", "round"]).join(base.rename("lr_auc"))
paired["diff"] = paired["auc"] - paired["lr_auc"]
g = paired.groupby(["question_set", "model"])["diff"]
table = table.merge(g.mean().rename("auc_vs_lr").reset_index(), on=["question_set", "model"])
table = table.merge(g.apply(lambda s: (s > 0).mean()).rename("rounds_better_than_lr").reset_index(),
                    on=["question_set", "model"])

pd.set_option("display.width", 250)
for set_name in QUESTION_SETS:
    print(f"\n=== {set_name} ===  (auc_vs_lr: positive means better than logistic regression, same splits)")
    print(table[table.question_set == set_name].drop(columns="question_set")
          .sort_values("auc", ascending=False).round(3).to_string(index=False))
table.round(4).to_csv(f"{OUT}/pcos_model_comparison.csv", index=False)
