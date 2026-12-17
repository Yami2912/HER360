"""
HER360 Safety F1: loads the model exported by the Colab notebook and scores audio.

Files (from Drive: results_F1/export/, copied into safety/models/ or pointed to by HER360_SAFETY_MODEL_DIR):
  alarm_config.json        thresholds calibrated in the notebook
  model_mfcc_lr.joblib     default model: no GPU or TensorFlow needed
  model_mfcc_rf.joblib     optional
The audio is never saved: it is scored in memory and dropped.
"""
from __future__ import annotations

import io
import json
import os
import pathlib
from typing import Dict, List, Optional

import numpy as np

from safety.ml import audio_features as AF
from safety.ml.alarm import AlarmRule

MODEL_FILES = {"MFCC+LR": "model_mfcc_lr.joblib", "MFCC+RF": "model_mfcc_rf.joblib"}
DEFAULT_DIR = pathlib.Path(__file__).resolve().parents[1] / "models"


class ModelNotLoaded(RuntimeError):
    pass


class AudioScorer:
    def __init__(self, model_dir: Optional[str] = None, model_name: Optional[str] = None,
                 budget_per_hour: Optional[float] = None) -> None:
        import joblib

        self.dir = pathlib.Path(model_dir or os.environ.get("HER360_SAFETY_MODEL_DIR") or DEFAULT_DIR)
        cfg_path = self.dir / "alarm_config.json"
        if not cfg_path.exists():
            raise ModelNotLoaded(f"no alarm_config.json in {self.dir}; run the F1 notebook and copy its export/ folder")
        self.config = json.loads(cfg_path.read_text())
        self.model_name = model_name or self.config.get("default_model", "MFCC+LR")
        if self.model_name not in MODEL_FILES:
            raise ModelNotLoaded(f"backend serves {list(MODEL_FILES)}, not {self.model_name!r}")
        self.model = joblib.load(self.dir / MODEL_FILES[self.model_name])
        b = budget_per_hour if budget_per_hour is not None else self.config.get("default_budget_per_hour", 1.0)
        key = f"{b:g}_per_hour"
        rules = self.config["rules"][self.model_name]
        if key not in rules:
            raise ModelNotLoaded(f"no calibrated rule {key!r}; available: {list(rules)}")
        self.budget_per_hour = float(b)
        self.rule = AlarmRule(**rules[key])
        self.version = f"F1-{self.model_name}-{self.config.get('created', 'unknown')}"

    def score_array(self, y: np.ndarray) -> List[float]:
        """Danger probability for every 1-s window (hop 0.5 s) of 16 kHz mono audio."""
        w = AF.frame_windows(y.astype(np.float32))
        fe = self.config.get("features", {})          # v2 models: loudness-normalised MFCC + spectral shape
        kind = fe.get("mfcc_kind", "mfcc")
        p = self.model.predict_proba(AF.batch_features(w, kind, normalize=fe.get("normalize", False)))[:, 1]
        if fe.get("silence_gate", False):
            p[AF.quiet_mask(w)] = 0.0
        return p.tolist()

    def score_bytes(self, data: bytes) -> List[float]:
        return self.score_array(decode_audio(data))

    def info(self) -> Dict:
        return {"model": self.model_name, "model_version": self.version, "budget_per_hour": self.budget_per_hour,
                "rule": self.rule.to_dict(), "quick_run": self.config.get("quick_run", False)}


def decode_audio(data: bytes) -> np.ndarray:
    """Any wav/flac/ogg bytes -> 16 kHz mono float32."""
    import librosa
    import soundfile as sf

    y, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    y = y.mean(axis=1)
    if sr != AF.SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=AF.SR)
    return y.astype(np.float32)
