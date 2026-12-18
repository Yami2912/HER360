"""
HER360 Safety F1: live detection for Walk With Me, tuned to the person using it.

Why this exists. The research notebooks measure a detector that has to work for everyone, everywhere, at a fixed
setting. On a real walk (and in a live demo) we can do better, the way Face ID enrols one face:

1. Two general detectors, each trained on far more audio than we have:
   - our trained distress classifier (v3: MFCC random forest gate + YAMNet embedding classifier), and
   - YAMNet's own AudioSet scores for Screaming, Yell, Crying, Wail, Whimper (trained on millions of YouTube clips).
   general score = the higher of the two.
2. Personal enrolment ("fine-tuning to her"): she records 3-5 of her own screams. Each window is compared with them
   (cosine similarity of YAMNet embeddings), but only counts when the window is clearly louder than her background.
3. Background calibration: 30-120 s of the place she is in (street, room). The alarm threshold is set just above the
   highest score that background reached, so that background alone would not have raised an alarm.
4. Help words: the phone/browser's speech recogniser sends what it heard; "help", "bachao", "chhodo", "save me" and
   similar start the same cancellable countdown.

Nothing here stores audio. Only scores, a few embeddings of her own enrolment clips, and thresholds are kept.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np

from safety.ml import audio_features as AF
from safety.ml.alarm import AlarmRule, alarm_times

DEFAULT_RULE = AlarmRule(threshold=0.6, k=2, n=4, refractory_s=10.0)   # before calibration: 1 s above 0.6 within 2 s
MIN_THRESHOLD, MAX_THRESHOLD = 0.35, 0.92
MARGIN = 0.10                     # threshold = highest background score + this margin
LOUDER_THAN_BG = 2.0              # a personal match only counts if the window is this many times louder than background
MAX_ENROLLED = 12                 # embeddings kept from her scream recordings
CENTROID_RATIO = 0.7              # a personal match needs >= 70% of her screams' spectral brightness
GENERAL_RATIO = 0.5               # ... and the trained detector at >= half the score it gave her screams

# Help words. English, Hindi (Latin and Devanagari) and Marathi, as speech recognisers usually write them.
HELP_WORDS = [
    "help", "help me", "save me", "somebody help", "someone help", "stop it", "leave me", "let me go", "police",
    "bachao", "bachaao", "bacha lo", "bachalo", "chhodo", "chodo", "chhod do", "chod do", "mujhe chhodo",
    "koi hai", "madad", "vachva", "vachava", "sodun dya", "sod",
    "बचाओ", "बचाव", "बचा लो", "छोड़ो", "छोड़ दो", "मुझे छोड़ो", "कोई है", "मदद", "पुलिस", "वाचवा", "सोडा",
]


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFC", text.lower())
    t = re.sub(r"[^\w\s\u0900-\u097F]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_HELP_PATTERNS = sorted({_norm(h) for h in HELP_WORDS}, key=len, reverse=True)


def match_help_words(text: str) -> Optional[str]:
    """The help phrase found in recognised speech, or None. Whole words only ("helpful" does not count)."""
    t = f" {_norm(text)} "
    for h in _HELP_PATTERNS:
        if h == "sod":
            continue                                    # too short to trust on its own
        if f" {h} " in t:
            return h
    return None


@dataclass
class PersonalProfile:
    user_id: str
    rule: AlarmRule = DEFAULT_RULE
    bg_seconds: float = 0.0
    bg_max_score: Optional[float] = None
    bg_rms: Optional[float] = None
    bg_false_alarms: Optional[int] = None
    scream_embs: List[np.ndarray] = field(default_factory=list)
    sim_floor: float = 0.6               # similarity background reaches; personal score starts above it
    bg_embs: Optional[np.ndarray] = None
    emb_mu: Optional[np.ndarray] = None  # background mean / spread per embedding number, so the comparison looks at
    emb_sd: Optional[np.ndarray] = None  # what makes her scream different from her background
    min_centroid_hz: Optional[float] = None   # her screams' brightness: lower-pitched sounds never count as her scream
    min_general: Optional[float] = None       # the trained model must agree at least this much
    bg_level: Optional[float] = None          # 99.5th percentile of the combined score on her background
    scream_peaks: List[float] = field(default_factory=list)   # combined score of each enrolled scream

    def to_dict(self) -> Dict:
        return {"user_id": self.user_id, "rule": self.rule.to_dict(), "background_seconds": round(self.bg_seconds, 1),
                "background_max_score": None if self.bg_max_score is None else round(self.bg_max_score, 3),
                "background_false_alarms": self.bg_false_alarms, "screams_enrolled": len(self.scream_embs),
                "personal_ready": bool(self.scream_embs)}


def _cos(a: np.ndarray, B: np.ndarray) -> np.ndarray:
    a = a / (np.linalg.norm(a) + 1e-9)
    B = B / (np.linalg.norm(B, axis=1, keepdims=True) + 1e-9)
    return B @ a


class LiveDetector:
    """Wraps an AudioScorer: general + YAMNet AudioSet + personal scores, and per-person calibration."""

    def __init__(self, scorer) -> None:
        self.scorer = scorer
        self.profiles: Dict[str, PersonalProfile] = {}

    def profile(self, user_id: str) -> PersonalProfile:
        return self.profiles.setdefault(user_id, PersonalProfile(user_id))

    # ---------- scoring ----------
    def _personal(self, p: PersonalProfile, a: Dict) -> np.ndarray:
        n = len(a["general"])
        if not p.scream_embs or "emb" not in a:
            return np.zeros(n)
        E = self._z(p, np.stack(p.scream_embs))
        sims = np.array([float(_cos(e, E).max()) for e in self._z(p, a["emb"])])
        score = np.clip((sims - p.sim_floor) / max(1e-6, 1 - p.sim_floor), 0, 1)
        if p.bg_rms:                                    # must be clearly louder than her background
            score = np.where(a["rms"] >= LOUDER_THAN_BG * p.bg_rms, score, 0.0)
        if p.min_centroid_hz is not None and "centroid" in a:   # must be about as bright (high-pitched) as her screams
            score = np.where(a["centroid"] >= CENTROID_RATIO * p.min_centroid_hz, score, 0.0)
        if p.min_general is not None:                   # and the general detector must partly agree
            score = np.where(np.asarray(a["general"]) >= GENERAL_RATIO * p.min_general, score, 0.0)
        return np.where(a["quiet"], 0.0, score)

    def score(self, user_id: str, y: np.ndarray) -> Dict:
        """Per-window scores of 16 kHz audio and the combined score the alarm rule uses."""
        p = self.profile(user_id)
        a = self.scorer.analyze(y)
        general = np.asarray(a["general"], dtype=np.float64)
        audioset = np.asarray(a.get("audioset", np.zeros_like(general)), dtype=np.float64)
        personal = self._personal(p, a)
        combined = np.maximum.reduce([general, audioset, personal])
        top = int(np.argmax(combined)) if len(combined) else 0
        return {"combined": combined, "general": general, "audioset": audioset, "personal": personal,
                "labels": a.get("label"), "emb": a.get("emb"), "rms": a["rms"], "quiet": a["quiet"],
                "centroid": a.get("centroid"),
                "peak": {"combined": float(combined.max()) if len(combined) else 0.0,
                         "general": float(general.max()) if len(general) else 0.0,
                         "audioset": float(audioset.max()) if len(audioset) else 0.0,
                         "personal": float(personal.max()) if len(personal) else 0.0,
                         "label": a["label"][top] if a.get("label") else None}}

    # ---------- calibration ----------
    def calibrate_background(self, user_id: str, y: np.ndarray) -> Dict:
        """Record the place she is in (no screaming). Sets the threshold just above what that background reached."""
        p = self.profile(user_id)
        r = self.score(user_id, y)
        comb = r["combined"]
        p.bg_seconds = len(y) / AF.SR
        p.bg_max_score = float(comb.max()) if len(comb) else 0.0
        loud = r["rms"][~r["quiet"]]
        p.bg_rms = float(np.median(loud)) if len(loud) else AF.SILENCE_RMS
        if r["emb"] is not None and len(r["emb"]):
            p.bg_embs = r["emb"][~r["quiet"]] if (~r["quiet"]).any() else r["emb"]
            p.emb_mu, p.emb_sd = p.bg_embs.mean(axis=0), p.bg_embs.std(axis=0) + 1e-3
            self._update_sim_floor(p)
            comb = self.score(user_id, y)["combined"]     # personal part re-scored with the new floor
        p.bg_level = float(np.quantile(comb, 0.995)) if len(comb) else 0.0
        self._set_threshold(p)
        p.bg_false_alarms = len(alarm_times(comb, p.rule))
        return p.to_dict()

    @staticmethod
    def _set_threshold(p: PersonalProfile) -> None:
        """Above the background by MARGIN; once screams are enrolled, halfway between background and her weakest
        enrolled scream (so loud non-scream sounds that only the general model half-likes do not reach it)."""
        if p.bg_level is None:
            thr = DEFAULT_RULE.threshold
        else:
            thr = p.bg_level + MARGIN
            if p.scream_peaks:
                thr = max(thr, (p.bg_level + min(p.scream_peaks)) / 2)
        thr = float(np.clip(thr, MIN_THRESHOLD, MAX_THRESHOLD))
        p.rule = AlarmRule(threshold=thr, k=DEFAULT_RULE.k, n=DEFAULT_RULE.n, refractory_s=DEFAULT_RULE.refractory_s)

    def enroll_scream(self, user_id: str, y: np.ndarray) -> Dict:
        """One recording of her scream (1-5 s). Keeps the two loudest windows' embeddings and reports whether the
        current setting would have caught it."""
        p = self.profile(user_id)
        r = self.score(user_id, y)
        if r["emb"] is None:
            return {**p.to_dict(), "enrolled": False, "reason": "this detector gives no embedding for enrolment",
                    "would_trigger": self._would_trigger(p, r["combined"]), "peak": r["peak"]}
        order = [i for i in np.argsort(r["rms"])[::-1][:2] if not r["quiet"][i]]
        for i in order:
            p.scream_embs.append(r["emb"][i])
        if order:
            g = float(min(r["general"][i] for i in order))
            p.min_general = g if p.min_general is None else min(p.min_general, g)
            if r.get("centroid") is not None:
                c = float(min(r["centroid"][i] for i in order))
                p.min_centroid_hz = c if p.min_centroid_hz is None else min(p.min_centroid_hz, c)
        p.scream_embs = p.scream_embs[-MAX_ENROLLED:]
        self._update_sim_floor(p)
        again = self.score(user_id, y)
        loud = [i for i in np.argsort(again["rms"])[::-1][:2] if not again["quiet"][i]]
        if loud:
            p.scream_peaks.append(float(min(again["combined"][i] for i in loud)))
            self._set_threshold(p)
        return {**p.to_dict(), "enrolled": True, "would_trigger": self._would_trigger(p, again["combined"]),
                "peak": again["peak"]}

    def reset(self, user_id: str) -> Dict:
        self.profiles.pop(user_id, None)
        return self.profile(user_id).to_dict()

    def _update_sim_floor(self, p: PersonalProfile) -> None:
        """Personal similarity starts counting above what her background already reaches (99.5th percentile)."""
        if p.scream_embs and p.bg_embs is not None and len(p.bg_embs):
            E = self._z(p, np.stack(p.scream_embs))
            bg = np.array([float(_cos(e, E).max()) for e in self._z(p, p.bg_embs)])
            p.sim_floor = float(np.clip(np.quantile(bg, 0.995) + 0.02, 0.3, 0.95))

    @staticmethod
    def _z(p: PersonalProfile, E: np.ndarray) -> np.ndarray:
        return (E - p.emb_mu) / p.emb_sd if p.emb_mu is not None else E

    @staticmethod
    def _would_trigger(p: PersonalProfile, combined: np.ndarray) -> bool:
        return int((np.asarray(combined) >= p.rule.threshold).sum()) >= p.rule.k
