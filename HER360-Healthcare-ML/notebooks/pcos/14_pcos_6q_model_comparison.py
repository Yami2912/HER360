"""
PCOS: 11 models on the 6 questions the app asks (age + 5 yes/no), 9 Dec 2026.
Scores: AUROC (5-fold CV repeated 10 times), share of healthy women flagged when 85% of PCOS cases are caught,
and a direction check: for each symptom, the share of patients whose predicted risk goes DOWN when the answer
changes from no to yes (clinically it should always go up).
Run from the repo folder HER360-Healthcare-ML:  python notebooks/pcos/14_pcos_6q_model_comparison.py
Writes notebooks/pcos/pcos_6q_model_comparison.csv
"""
import pathlib, warnings
import numpy as np, pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.metrics import roc_auc_score
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier, GradientBoostingClassifier
from sklearn.svm import SVC
from sklearn.naive_bayes import BernoulliNB
from sklearn.tree import DecisionTreeClassifier
from sklearn.neural_network import MLPClassifier
warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[2]

d = pd.read_excel(ROOT / "datasets" / "pcos" / "PCOS_data_without_infertility.xlsx", sheet_name="Full_new")
d.columns = [c.strip() for c in d.columns]
for c in d.columns:
    d[c] = pd.to_numeric(d[c], errors="coerce")
d["irr"] = (d["Cycle(R/I)"] == 4).astype(int)
y = d["PCOS (Y/N)"].astype(int).to_numpy()
SYM = ["irr", "Weight gain(Y/N)", "hair growth(Y/N)", "Skin darkening (Y/N)", "Pimples(Y/N)"]
X = d[["Age (yrs)"] + SYM].copy()
X["Age (yrs)"] = X["Age (yrs)"].clip(lower=20)

M = {"Logistic regression": LogisticRegression(max_iter=2000), "KNN (k=25)": KNeighborsClassifier(25),
     "Random Forest": RandomForestClassifier(300, min_samples_leaf=5, random_state=0),
     "Extra Trees": ExtraTreesClassifier(300, min_samples_leaf=5, random_state=0),
     "Gradient Boosting": GradientBoostingClassifier(random_state=0), "SVM (RBF)": SVC(probability=True, random_state=0),
     "Naive Bayes": BernoulliNB(), "Decision Tree": DecisionTreeClassifier(max_depth=4, random_state=0),
     "Neural net (MLP)": MLPClassifier(hidden_layer_sizes=(32, 16), max_iter=2000, random_state=0)}
try:
    from xgboost import XGBClassifier
    M["XGBoost"] = XGBClassifier(n_estimators=200, max_depth=3, learning_rate=0.05, eval_metric="logloss", random_state=0)
except ImportError:
    pass
try:
    from lightgbm import LGBMClassifier
    M["LightGBM"] = LGBMClassifier(n_estimators=200, learning_rate=0.05, verbose=-1, random_state=0)
except ImportError:
    pass


def pipe(m):
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), m)


rows = []
for name, m in M.items():
    aucs, flagged = [], []
    for r in range(10):
        p = cross_val_predict(pipe(m), X, y, cv=StratifiedKFold(5, shuffle=True, random_state=r), method="predict_proba")[:, 1]
        aucs.append(roc_auc_score(y, p))
        flagged.append((p[y == 0] >= np.quantile(p[y == 1], 0.15)).mean())
    fitted = pipe(m).fit(X, y)
    wrong = {}
    for s in SYM:
        a, b = X.copy(), X.copy()
        a[s], b[s] = 0, 1
        wrong[s] = (fitted.predict_proba(b)[:, 1] - fitted.predict_proba(a)[:, 1] < -1e-6).mean()
    rows.append(dict(model=name, auroc=np.mean(aucs), auroc_sd=np.std(aucs), healthy_flagged_at_85pct_recall=np.mean(flagged),
                     worst_wrong_direction=max(wrong.values()),
                     wrong_direction_symptoms=", ".join(f"{k} {v:.0%}" for k, v in wrong.items() if v > 0.01) or "none"))
res = pd.DataFrame(rows).sort_values("auroc", ascending=False)
res.to_csv(ROOT / "notebooks" / "pcos" / "pcos_6q_model_comparison.csv", index=False)
print(res.round(3).to_string(index=False))
