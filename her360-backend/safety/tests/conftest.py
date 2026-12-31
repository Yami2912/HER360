"""Shared test setup: repo root on the path, synthetic audio, and a tiny trained model folder."""
import io
import json
import os
import pathlib
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from safety.ml import audio_features as AF  # noqa: E402

os.environ["HER360_SAFETY_TUNING_DIR"] = tempfile.mkdtemp(prefix="her360_tuning_")   # never the real folder

SR = AF.SR


def tone(f0, seconds, wobble=0.0, noise=0.05, seed=0):
    """'Scream' = high wobbling tone; 'normal' = low tone. Synthetic, for tests only."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(SR * seconds)) / SR
    f = f0 * (1 + wobble * np.sin(2 * np.pi * 6 * t))
    return (0.3 * np.sin(2 * np.pi * np.cumsum(f) / SR) + noise * rng.standard_normal(t.size)).astype(np.float32)


def scream(seconds, seed=0):
    return tone(1100, seconds, 0.08, 0.05, seed)


def calm(seconds, seed=0):
    return tone(200, seconds, 0.0, 0.1, seed)


def wav_bytes(y, sr=SR):
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, y, sr, format="WAV")
    return buf.getvalue()


@pytest.fixture(scope="session")
def model_dir(tmp_path_factory):
    """Train a tiny MFCC + Logistic Regression model on synthetic tones and save it like the notebook does."""
    import joblib
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    X, y = [], []
    for i in range(40):
        X.append(AF.mfcc_stats(scream(1, seed=i))); y.append(1)
        X.append(AF.mfcc_stats(calm(1, seed=100 + i))); y.append(0)
    m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(np.array(X), np.array(y))
    d = tmp_path_factory.mktemp("model")
    joblib.dump(m, d / "model_mfcc_lr.joblib")
    rule = {"threshold": 0.5, "k": 3, "n": 4, "refractory_s": 10.0}
    (d / "alarm_config.json").write_text(json.dumps({
        "created": "test", "quick_run": True, "default_model": "MFCC+LR", "default_budget_per_hour": 1.0,
        "rules": {"MFCC+LR": {"1_per_hour": rule}}}))
    return str(d)


class FakeClock:
    def __init__(self):
        self.t = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def clock():
    return FakeClock()
