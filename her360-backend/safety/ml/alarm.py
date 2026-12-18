"""
HER360 Safety F1: turning per-window danger scores into alarms, and measuring false alarms.

Plain words:
- The model gives a danger probability for every 1-s window (hop 0.5 s).
- Vote rule: raise an alarm only if at least `k` of the last `n` windows are above the threshold.
  One horn or one shout is not enough; a sustained scream is.
- Refractory period: after an alarm, ignore new alarms for `refractory_s` seconds (the user is already
  in the countdown), so one long scream counts as one alarm, not ten.
- False alarms per hour (FA/h): alarms raised on audio with no danger in it, divided by its length in hours.
- Calibration: try many thresholds on "calibration" everyday audio and keep the lowest threshold whose
  FA/h stays within a budget (e.g. 1 per hour). Then check that budget on *different* audio.
  This is an empirical, conformal-style quantile rule: it only holds when the new audio resembles the
  calibration audio, which is exactly what the cross-dataset test checks.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, Iterable, List, Sequence

import numpy as np

from .audio_features import HOP_S, WIN_S


@dataclass(frozen=True)
class AlarmRule:
    threshold: float = 0.5
    k: int = 3                 # windows above threshold ...
    n: int = 4                 # ... out of the last n windows (n=4 at 0.5 s hop spans 2.5 s)
    refractory_s: float = 10.0

    def to_dict(self) -> Dict[str, float]:
        return asdict(self)


def alarm_times(scores: Sequence[float], rule: AlarmRule, hop_s: float = HOP_S) -> List[float]:
    """Times (s, end of the triggering window) at which alarms fire for one stream of window scores."""
    s = np.asarray(scores, dtype=np.float64)
    if s.size == 0:
        return []
    above = (s >= rule.threshold).astype(np.int32)
    # count of windows above threshold in the trailing n-window block ending at i
    csum = np.concatenate([[0], np.cumsum(above)])
    out: List[float] = []
    last = -np.inf
    for i in range(s.size):
        lo = max(0, i - rule.n + 1)
        if csum[i + 1] - csum[lo] >= rule.k:
            t = i * hop_s + WIN_S
            if t - last >= rule.refractory_s:
                out.append(t)
                last = t
    return out


def stream_duration_s(n_windows: int, hop_s: float = HOP_S) -> float:
    """Length of audio covered by n windows."""
    if n_windows <= 0:
        return 0.0
    return (n_windows - 1) * hop_s + WIN_S


def false_alarm_stats(streams: Iterable[Sequence[float]], rule: AlarmRule,
                      durations_s: Iterable[float] | None = None) -> Dict[str, float]:
    """For danger-free streams: number of alarms, hours, FA/h and share of clips with >= 1 alarm."""
    streams = [np.asarray(s) for s in streams]
    if durations_s is None:
        durations_s = [stream_duration_s(len(s)) for s in streams]
    durations_s = list(durations_s)
    counts = [len(alarm_times(s, rule)) for s in streams]
    hours = float(np.sum(durations_s)) / 3600.0
    n_alarms = int(np.sum(counts))
    return {
        "n_clips": len(streams),
        "hours": hours,
        "n_alarms": n_alarms,
        "fa_per_hour": n_alarms / hours if hours > 0 else float("nan"),
        "clips_flagged": int(np.sum(np.asarray(counts) > 0)),
        "clips_flagged_pct": 100.0 * float(np.mean(np.asarray(counts) > 0)) if counts else float("nan"),
    }


def calibrate_threshold(streams: Sequence[Sequence[float]], budget_fa_per_hour: float,
                        k: int = 3, n: int = 4, refractory_s: float = 10.0,
                        grid: Iterable[float] | None = None,
                        durations_s: Sequence[float] | None = None) -> AlarmRule:
    """Lowest threshold on the grid whose FA/h on the calibration streams is <= budget.
    Lower threshold = more sensitive, so we take the most sensitive one that respects the budget.
    If none does, returns the highest grid value (and the caller should report that the budget was not met)."""
    grid = np.round(np.linspace(0.05, 0.995, 190), 4) if grid is None else np.asarray(sorted(grid))
    for t in grid:
        rule = AlarmRule(float(t), k, n, refractory_s)
        if false_alarm_stats(streams, rule, durations_s)["fa_per_hour"] <= budget_fa_per_hour:
            return rule
    return AlarmRule(float(grid[-1]), k, n, refractory_s)


def event_detected(scores: Sequence[float], rule: AlarmRule, event_start_s: float, event_end_s: float,
                   tolerance_s: float = 2.0, hop_s: float = HOP_S) -> bool:
    """True if an alarm fires between the event start and (end + tolerance)."""
    for t in alarm_times(scores, rule, hop_s):
        if event_start_s <= t <= event_end_s + tolerance_s:
            return True
    return False


def bootstrap_ci(values: Sequence[float], stat=np.mean, n_boot: int = 2000, alpha: float = 0.05,
                 seed: int = 0) -> tuple[float, float]:
    """Percentile bootstrap confidence interval (resampling clips)."""
    v = np.asarray(values, dtype=np.float64)
    if v.size == 0:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    boots = [stat(v[rng.integers(0, v.size, v.size)]) for _ in range(n_boot)]
    return (float(np.quantile(boots, alpha / 2)), float(np.quantile(boots, 1 - alpha / 2)))
