"""
HER360 Safety F1: audio features shared by the training notebook and the backend.

One file so that training and serving compute exactly the same numbers.

Plain words:
- Every clip is turned into 16 kHz mono audio, then cut into 1-second windows that overlap by half (hop 0.5 s).
- MFCC stats: 40 MFCCs + their change over time (deltas), summarised by mean and std -> 160 numbers per window.
  Cheap, classic speech features; used by the Logistic Regression and Random Forest models.
- Log-mel: the sound drawn as a small image (64 pitch bands x ~101 time steps) for the CNN.
"""
from __future__ import annotations

from typing import Iterator, Tuple

import numpy as np

SR = 16_000            # sample rate every clip is converted to
WIN_S = 1.0            # window length in seconds (Fime clips are 1 s)
HOP_S = 0.5            # hop between windows in seconds
N_MFCC = 40
N_MELS = 64
N_FFT = 400            # 25 ms
HOP_LENGTH = 160       # 10 ms -> 101 frames per 1 s window

WIN = int(SR * WIN_S)
HOP = int(SR * HOP_S)


def load_audio(path: str, sr: int = SR) -> np.ndarray:
    """Read any wav/flac/mp3, convert to mono float32 at `sr`."""
    import librosa
    y, _ = librosa.load(path, sr=sr, mono=True)
    return fix_scale(y.astype(np.float32))


def fix_scale(y: np.ndarray) -> np.ndarray:
    """Some datasets (Fime et al.) store float WAVs whose samples are integer-scale (up to +-32768) instead of
    +-1. Bring those back to the standard range; normal audio (peak <= 1.5) is left untouched."""
    peak = float(np.max(np.abs(y))) if len(y) else 0.0
    if peak > 1.5:
        y = y / 32768.0 if peak <= 40000 else y / peak
    return y.astype(np.float32)


def fix_length(y: np.ndarray, n: int = WIN) -> np.ndarray:
    """Pad with zeros or cut so the clip is exactly n samples."""
    if len(y) >= n:
        return y[:n]
    return np.pad(y, (0, n - len(y)))


def frame_windows(y: np.ndarray, win: int = WIN, hop: int = HOP) -> np.ndarray:
    """Cut long audio into overlapping windows: shape (n_windows, win). Short audio -> one padded window."""
    if len(y) <= win:
        return fix_length(y, win)[None, :]
    n = 1 + (len(y) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    return y[idx]


def window_times(n_windows: int, hop_s: float = HOP_S) -> np.ndarray:
    """Start time (s) of each window."""
    return np.arange(n_windows) * hop_s


def mfcc_stats(win: np.ndarray, sr: int = SR) -> np.ndarray:
    """160 numbers for one 1-s window: mean and std of 40 MFCCs and 40 deltas."""
    import librosa
    w = fix_length(win)
    m = librosa.feature.mfcc(y=w, sr=sr, n_mfcc=N_MFCC, n_fft=N_FFT, hop_length=HOP_LENGTH)
    d = librosa.feature.delta(m)
    return np.concatenate([m.mean(1), m.std(1), d.mean(1), d.std(1)]).astype(np.float32)


def logmel(win: np.ndarray, sr: int = SR) -> np.ndarray:
    """Log-mel image (64 x 101) for one 1-s window, in dB, clipped to an 80 dB range."""
    import librosa
    w = fix_length(win)
    s = librosa.feature.melspectrogram(y=w, sr=sr, n_fft=N_FFT, hop_length=HOP_LENGTH, n_mels=N_MELS, power=2.0)
    db = librosa.power_to_db(s, ref=1.0, top_db=None)
    db = np.maximum(db, db.max() - 80.0)
    return db.astype(np.float32)


TARGET_RMS = 0.05      # every window is scaled to this loudness before features (v2), so loudness cannot be a shortcut
SILENCE_RMS = 1e-3     # quieter than this (about -60 dBFS) cannot be a scream: scored 0 without asking the model


def normalize_rms(w: np.ndarray, target: float = TARGET_RMS, floor: float = SILENCE_RMS) -> np.ndarray:
    """Scale a window to a fixed loudness. Near-silent windows are scaled as if at `floor`, so noise is not blown up."""
    return (w * (target / max(rms(w), floor))).astype(np.float32)


def spectral_stats(win: np.ndarray, sr: int = SR) -> np.ndarray:
    """Shape-of-the-spectrum features that suit screams (bright, high-pitched, tonal): mean and std of
    centroid, bandwidth, roll-off, flatness, zero-crossing rate and 7 spectral-contrast bands -> 24 numbers."""
    import librosa
    w = fix_length(win)
    S = np.abs(librosa.stft(w, n_fft=N_FFT, hop_length=HOP_LENGTH)) + 1e-10
    feats = [librosa.feature.spectral_centroid(S=S, sr=sr) / (sr / 2),
             librosa.feature.spectral_bandwidth(S=S, sr=sr) / (sr / 2),
             librosa.feature.spectral_rolloff(S=S, sr=sr) / (sr / 2),
             librosa.feature.spectral_flatness(S=S),
             librosa.feature.zero_crossing_rate(w, frame_length=N_FFT, hop_length=HOP_LENGTH),
             librosa.feature.spectral_contrast(S=S, sr=sr, n_bands=6) / 50.0]
    F = np.concatenate([f[:, :S.shape[1]] for f in feats], axis=0)
    return np.concatenate([F.mean(axis=1), F.std(axis=1)]).astype(np.float32)


def batch_features(windows: np.ndarray, kind: str, normalize: bool = False) -> np.ndarray:
    """Features for a stack of windows. kind = 'mfcc' -> (n, 160); 'mfcc_plus' -> (n, 184) = MFCC + spectral shape;
    'logmel' -> (n, 64, 101). normalize=True scales each window to TARGET_RMS first (v2 models)."""
    if normalize:
        windows = [normalize_rms(w) for w in windows]
    if kind == "mfcc":
        return np.stack([mfcc_stats(w) for w in windows])
    if kind == "mfcc_plus":
        return np.stack([np.concatenate([mfcc_stats(w), spectral_stats(w)]) for w in windows])
    if kind == "logmel":
        return np.stack([logmel(w) for w in windows])
    raise ValueError(f"unknown feature kind {kind!r}")


def quiet_mask(windows) -> np.ndarray:
    """True for windows too quiet to be a scream."""
    return np.array([rms(w) < SILENCE_RMS for w in windows], dtype=bool)


def rms(y: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(y), dtype=np.float64)) + 1e-12)


def mix_at_snr(background: np.ndarray, event: np.ndarray, start: int, snr_db: float) -> np.ndarray:
    """Insert `event` into a copy of `background` at sample `start`, scaled so that
    event RMS / background RMS (over the same stretch) equals snr_db."""
    out = background.copy()
    end = min(len(out), start + len(event))
    seg = out[start:end]
    ev = event[: end - start]
    scale = rms(seg) * (10 ** (snr_db / 20.0)) / rms(ev)
    out[start:end] = seg + scale * ev
    peak = np.max(np.abs(out))
    if peak > 1.0:
        out = out / peak
    return out


def spectral_centroid_hz(windows) -> np.ndarray:
    """Average spectral centroid (Hz) of each window: higher = brighter / higher-pitched sound."""
    import librosa
    out = []
    for w in windows:
        S = np.abs(librosa.stft(fix_length(w), n_fft=N_FFT, hop_length=HOP_LENGTH)) + 1e-10
        out.append(float(librosa.feature.spectral_centroid(S=S, sr=SR).mean()))
    return np.array(out)
