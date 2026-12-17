from pathlib import Path
import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, roc_auc_score, classification_report

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "generated"
MODELS = ROOT / "models"
DATA.mkdir(parents=True, exist_ok=True)
MODELS.mkdir(parents=True, exist_ok=True)

def generate_synthetic_data(n=6000, seed=42):
    rng = np.random.default_rng(seed)
    age = rng.integers(16, 41, n)
    goal = rng.integers(0, 2, n)
    income = rng.integers(0, 2, n)
    employment = rng.integers(0, 2, n)
    risk = rng.integers(0, 2, n)
    liquidity = rng.integers(0, 2, n)
    knowledge = rng.integers(0, 2, n)
    # Illustrative synthetic rubric; these are not real user/expert labels.
    z = (-1.4 + 1.45*goal + .55*income + .35*employment +
         .35*risk + .45*liquidity + .25*knowledge +
         .04*(age >= 18) + rng.normal(0, .55, n))
    prob = 1 / (1 + np.exp(-z))
    label = (rng.random(n) < prob).astype(int)
    return pd.DataFrame({"age": age, "goal_match": goal, "income_fit": income,
                         "employment_match": employment, "risk_match": risk,
                         "liquidity_match": liquidity, "knowledge_match": knowledge,
                         "relevance_label": label})

def main():
    df = generate_synthetic_data()
    csv = DATA / "synthetic_relevance_training.csv"
    df.to_csv(csv, index=False)
    features = ["age", "goal_match", "income_fit", "employment_match",
                "risk_match", "liquidity_match", "knowledge_match"]
    X_train, X_test, y_train, y_test = train_test_split(
        df[features], df.relevance_label, test_size=.2, random_state=42, stratify=df.relevance_label)
    model = RandomForestClassifier(n_estimators=250, max_depth=8,
                                   min_samples_leaf=5, class_weight="balanced",
                                   random_state=42)
    model.fit(X_train, y_train)
    probs = model.predict_proba(X_test)[:, 1]
    preds = (probs >= .5).astype(int)
    model_path = MODELS / "finance_relevance_model.joblib"
    joblib.dump(model, model_path)
    print("Dataset:", csv)
    print("Model:", model_path)
    print("Synthetic holdout accuracy:", round(accuracy_score(y_test, preds), 3))
    print("Synthetic holdout ROC-AUC:", round(roc_auc_score(y_test, probs), 3))
    print(classification_report(y_test, preds, zero_division=0))
    print("WARNING: metrics only measure agreement with the synthetic rubric, not real-world recommendation quality.")

if __name__ == "__main__":
    main()
