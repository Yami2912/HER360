from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC


def _find_dataset_path() -> Path:
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        candidate = ancestor / "datasets" / "mental_health" / "01_emotion_concern_texts.csv"
        if candidate.exists():
            return candidate
    return here.parents[5] / "datasets" / "mental_health" / "01_emotion_concern_texts.csv"


DEFAULT_DATASET_PATH = _find_dataset_path()


class MentalHealthTextAnalyzer:
    """Lightweight TF-IDF + linear model baseline for emotion and concern signals."""

    def __init__(self, dataset_path: Path = DEFAULT_DATASET_PATH) -> None:
        self.dataset_path = Path(dataset_path)
        self.emotion_pipe: Pipeline | None = None
        self.concern_pipe: Pipeline | None = None
        self._fit()

    def _make_vectorizer(self) -> FeatureUnion:
        return FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), lowercase=True, min_df=1)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2)),
        ])

    def _fit(self) -> None:
        df = pd.read_csv(self.dataset_path)
        texts = df["user_text"].fillna("")

        self.emotion_pipe = Pipeline([
            ("tfidf", self._make_vectorizer()),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
        ])
        self.emotion_pipe.fit(texts, df["primary_emotion"])

        self.concern_pipe = Pipeline([
            ("tfidf", self._make_vectorizer()),
            ("clf", LinearSVC(class_weight="balanced", random_state=42)),
        ])
        self.concern_pipe.fit(texts, df["concern_category"])

    def predict(self, user_text: str, top_k: int = 3) -> dict[str, Any]:
        assert self.emotion_pipe is not None and self.concern_pipe is not None
        cleaned = (user_text or "").strip()
        if not cleaned:
            return {
                "primary_emotion": None,
                "top_emotions": [],
                "primary_concern": None,
                "top_concerns": [],
                "disclaimer": "Non-clinical prototyping signal only; not a medical or psychiatric diagnosis.",
            }

        emo_probs = self.emotion_pipe.predict_proba([cleaned])[0]
        emo_classes = self.emotion_pipe.classes_
        emo_idx = np.argsort(emo_probs)[::-1][:top_k]
        top_emotions = [
            {"label": str(emo_classes[i]), "score": round(float(emo_probs[i]), 4)}
            for i in emo_idx
        ]

        con_scores = self.concern_pipe.decision_function([cleaned])[0]
        con_classes = self.concern_pipe.classes_
        con_idx = np.argsort(con_scores)[::-1][:top_k]
        top_concerns = [
            {"label": str(con_classes[i]), "margin_score": round(float(con_scores[i]), 4)}
            for i in con_idx
        ]

        return {
            "primary_emotion": top_emotions[0]["label"],
            "top_emotions": top_emotions,
            "primary_concern": top_concerns[0]["label"],
            "top_concerns": top_concerns,
            "disclaimer": "Non-clinical prototyping signal only; not a medical or psychiatric diagnosis.",
        }
