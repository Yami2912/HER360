"""
HER360 Safety F1: loads the model exported by the Colab notebook and scores audio.

Files (the notebook's export/ folder, copied into safety/models/ or pointed to by HER360_SAFETY_MODEL_DIR):
  v1/v2: alarm_config.json + model_mfcc_lr.joblib / model_mfcc_rf.joblib   (no TensorFlow needed)
  v3:    alarm_config.json ("version": "v3") + stage1_rf.joblib + stage2_lr.joblib
         Two-stage: stage 1 (MFCC+ random forest) must fire AND stage 2 (YAMNet embedding, 5 classes) must say
         scream/cry. If YAMNet cannot load on this machine (no TensorFlow / no internet the first time), the scorer
         falls back to the stage-1-only rule calibrated for the same budget, and says so in info().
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


def melstats(w: np.ndarray) -> np.ndarray:
    """128-number log-mel summary (the notebook's stand-in when YAMNet is unavailable)."""
    m = AF.logmel(AF.normalize_rms(w))
    return np.concatenate([m.mean(axis=1), m.std(axis=1)]).astype(np.float32)


# AudioSet classes that mean someone may be in distress. "Shout" and "Children shouting" are left out on purpose:
# they are common on streets (vendors, playgrounds) and would raise false alarms on a walk.
AUDIOSET_DISTRESS = ("Screaming", "Yell", "Crying, sobbing", "Wail, moan", "Battle cry", "Whimper")


# Ordinary talking, however loud. Measured 26 Dec 2026 with YAMNet on speech (normal and overdriven) and screams:
# talking scored ~0 on every distress class, screams scored high on them and low on speech.
AUDIOSET_TALKING = ("Speech", "Child speech, kid speaking", "Conversation", "Narration, monologue", "Shout")
TALK_MIN, TALK_DISTRESS_MAX = 0.2, 0.05     # "talking" = speech at least this, and almost no distress heard
SCREAM_GAIN = 3.0                           # YAMNet is cautious about "Screaming" in 1-s windows: 0.2 already counts as 0.6


class _YamnetEmbedder:
    """Pretrained YAMNet (AudioSet). Gives our classifier its 1,024-number embedding, and its own AudioSet scores."""
    def __init__(self) -> None:
        import csv
        import tensorflow as tf
        import tensorflow_hub as hub
        self.tf, self.model = tf, hub.load("https://tfhub.dev/google/yamnet/1")
        self.names = [r["display_name"] for r in csv.DictReader(open(self.model.class_map_path().numpy().decode()))]
        self.distress_idx = [self.names.index(c) for c in AUDIOSET_DISTRESS if c in self.names]
        self.talking_idx = [self.names.index(c) for c in AUDIOSET_TALKING if c in self.names]
        self.scream_idx = self.names.index("Screaming")

    def run(self, windows):
        """-> (embeddings (n, 1024) of the loudness-normalised windows, AudioSet scores (n, 521) of the raw windows)."""
        embs, scores = [], []
        for w in windows:
            _, emb, _ = self.model(self.tf.constant(AF.normalize_rms(w)))
            sc, _, _ = self.model(self.tf.constant(np.clip(w, -1, 1).astype(np.float32)))
            embs.append(emb.numpy().mean(axis=0)); scores.append(sc.numpy().max(axis=0))
        return np.stack(embs).astype(np.float32), np.stack(scores).astype(np.float32)

    def __call__(self, windows) -> np.ndarray:
        return self.run(windows)[0]


def is_talking(speech: np.ndarray, distress: np.ndarray) -> np.ndarray:
    return (np.asarray(speech) >= TALK_MIN) & (np.asarray(distress) < TALK_DISTRESS_MAX)


class AudioScorer:
    def __init__(self, model_dir: Optional[str] = None, model_name: Optional[str] = None,
                 budget_per_hour: Optional[float] = None) -> None:
        import joblib

        self.dir = pathlib.Path(model_dir or os.environ.get("HER360_SAFETY_MODEL_DIR") or DEFAULT_DIR)
        cfg_path = self.dir / "alarm_config.json"
        if not cfg_path.exists():
            raise ModelNotLoaded(f"no alarm_config.json in {self.dir}; run the F1 notebook and copy its export/ folder")
        self.config = json.loads(cfg_path.read_text())
        self.note: Optional[str] = None
        if self.config.get("version") == "v3":
            self._init_v3(joblib, model_name, budget_per_hour)
            return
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

    def _init_v3(self, joblib, method: Optional[str], budget: Optional[float]) -> None:
        c = self.config
        self.s1 = joblib.load(self.dir / c["stage1_model"])
        self.s2 = joblib.load(self.dir / c["stage2_model"])
        self.classes, self.distress = c["classes"], c["distress"]
        method = method or c["default"]["method"]
        b = float(budget if budget is not None else c["default"]["budget_per_hour"])
        self.embedder = None
        if method != "stage 1 only":
            try:
                self.embedder = _YamnetEmbedder() if c["embedding"] == "yamnet" else (lambda ws: np.stack([melstats(w) for w in ws]))
            except Exception as e:                       # no TensorFlow here: use the stage-1 rule for this budget
                self.note = f"stage 2 unavailable ({type(e).__name__}); using the stage-1-only rule"
                method = "stage 1 only"
        r = c["rules"].get(f"{method}@{b:g}")
        if r is None:
            raise ModelNotLoaded(f"no calibrated rule for {method!r} at {b:g}/h; available: "
                                 f"{[k for k, v in c['rules'].items() if v]}")
        self.method, self.budget_per_hour, self.t1 = method, b, float(r["t1"])
        self.rule = AlarmRule(threshold=r["threshold"], k=r["k"], n=r["n"], refractory_s=r["refractory_s"])
        self.model_name = f"v3 {method}"
        self.version = f"F1-v3-{method}-{c.get('created', 'unknown')}"

    def analyze(self, y: np.ndarray) -> Dict[str, np.ndarray]:
        """Everything the live demo shows, per 1-s window (hop 0.5 s):
        general = our trained detector (v3 two-stage; v1/v2 single model), audioset = YAMNet's own distress-class
        score (when YAMNet is loaded), emb = embedding used for personal enrolment, label = YAMNet's top class."""
        w = AF.frame_windows(np.asarray(y, dtype=np.float32))
        out: Dict[str, object] = {"quiet": AF.quiet_mask(w), "rms": np.array([AF.rms(x) for x in w]),
                                  "centroid": AF.spectral_centroid_hz(w)}
        if self.config.get("version") == "v3" and isinstance(self.embedder, _YamnetEmbedder):
            emb, sc = self.embedder.run(w)
            s1 = self.s1.predict_proba(AF.batch_features(w, "mfcc_plus", normalize=True))[:, 1]
            probs = self.s2.predict_proba(emb)
            s2 = probs[:, [self.classes.index(k) for k in self.distress]].sum(axis=1)
            out["general"] = s2 if self.method == "stage 2 only" else (s1 if self.method == "stage 1 only"
                                                                         else np.where(s1 >= self.t1, s2, 0.0))
            distress = sc[:, self.embedder.distress_idx].max(axis=1)
            # loud talking is not a scream: our own model's score does not count on windows YAMNet hears as only talking
            out["talking"] = is_talking(sc[:, self.embedder.talking_idx].max(axis=1), distress)
            out["general"] = np.where(out["talking"], 0.0, out["general"])
            out["audioset"] = np.maximum(distress, np.minimum(1.0, SCREAM_GAIN * sc[:, self.embedder.scream_idx]))
            out["emb"] = emb
            out["label"] = [self.embedder.names[i] for i in sc.argmax(axis=1)]
            out["class_probs"] = probs
        else:
            out["general"] = np.asarray(self.score_array(y), dtype=np.float64)
            out["emb"] = AF.batch_features(w, "mfcc_plus", normalize=True)   # for personal enrolment without YAMNet
        q = out["quiet"]
        out["general"] = np.where(q, 0.0, out["general"])
        if "audioset" in out:
            out["audioset"] = np.where(q, 0.0, out["audioset"])
        return out

    @property
    def hears_talking(self) -> bool:
        """True when YAMNet is loaded, so loud talking can be told apart from screams."""
        return isinstance(getattr(self, "embedder", None), _YamnetEmbedder)

    def _score_v3(self, w) -> np.ndarray:
        s1 = self.s1.predict_proba(AF.batch_features(w, "mfcc_plus", normalize=True))[:, 1]
        if self.method == "stage 1 only":
            p = s1
        else:
            probs = self.s2.predict_proba(self.embedder(w))
            s2 = probs[:, [self.classes.index(k) for k in self.distress]].sum(axis=1)
            p = s2 if self.method == "stage 2 only" else np.where(s1 >= self.t1, s2, 0.0)
        p = np.asarray(p, dtype=np.float64)
        p[AF.quiet_mask(w)] = 0.0
        return p

    def score_array(self, y: np.ndarray) -> List[float]:
        """Danger score for every 1-s window (hop 0.5 s) of 16 kHz mono audio."""
        w = AF.frame_windows(y.astype(np.float32))
        if self.config.get("version") == "v3":
            return self._score_v3(w).tolist()
        fe = self.config.get("features", {})          # v2 models: loudness-normalised MFCC + spectral shape
        kind = fe.get("mfcc_kind", "mfcc")
        p = self.model.predict_proba(AF.batch_features(w, kind, normalize=fe.get("normalize", False)))[:, 1]
        if fe.get("silence_gate", False):
            p[AF.quiet_mask(w)] = 0.0
        return p.tolist()

    def score_bytes(self, data: bytes) -> List[float]:
        return self.score_array(decode_audio(data))

    def info(self) -> Dict:
        d = {"model": self.model_name, "model_version": self.version, "budget_per_hour": self.budget_per_hour,
             "rule": self.rule.to_dict(), "quick_run": self.config.get("quick_run", False),
             "can_tell_talking_from_screams": self.hears_talking}
        if self.config.get("version") == "v3":
            d["stage1_threshold"] = self.t1
            if self.note:
                d["note"] = self.note
        return d


def decode_audio(data: bytes) -> np.ndarray:
    """wav/flac/ogg bytes -> 16 kHz mono float32; phone formats (m4a, mp3, aac, opus) through ffmpeg if installed."""
    import librosa
    import soundfile as sf

    try:
        y, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    except Exception:
        import shutil, subprocess
        exe = shutil.which("ffmpeg")
        if not exe:
            try:
                import imageio_ffmpeg
                exe = imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:
                raise ValueError("this audio format needs ffmpeg (install ffmpeg or `pip install imageio-ffmpeg`)")
        raw = subprocess.run([exe, "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(AF.SR), "-f", "f32le", "-"],
                             input=data, capture_output=True, check=True).stdout
        return AF.fix_scale(np.frombuffer(raw, dtype=np.float32).copy())
    y = y.mean(axis=1)
    if sr != AF.SR:
        y = librosa.resample(y, orig_sr=sr, target_sr=AF.SR)
    return AF.fix_scale(y.astype(np.float32))
