"""
HER360 Safety F1: checks for data leakage between training and test clips.

Plain words: the Fime dataset cut long recordings (many from films and series) into 1-second slices and
split the slices 70/30 at random. Neighbouring slices of the same scream can then land in both train and
test, so the model is tested on "nearly seen" audio and the accuracy looks better than it really is.

Three checks:
1. Exact duplicates: the same audio samples in both train and test (hash of the decoded audio).
2. Near duplicates: a test clip whose features are almost identical to a training clip (cosine >= 0.999).
3. Group split: keep clips that probably come from the same recording together on one side.
   - by file-name prefix, if names look like "<recording>_<n>.wav";
   - otherwise by blocks of consecutively numbered files ("women (1)", "women (2)", ...), on the
     assumption that neighbouring numbers come from the same source. The notebook prints the names so
     you can check which assumption fits before trusting it.
"""
from __future__ import annotations

import hashlib
import os
import re
from collections import Counter
from typing import Dict, List, Sequence

import numpy as np

_TRAIL = re.compile(r"[\s_\-\.]*[\(\[]?\d+[\)\]]?$")
_NUM = re.compile(r"(\d+)")


def audio_hash(y: np.ndarray) -> str:
    """md5 of the audio quantised to 16-bit, so identical audio in different files gets the same hash."""
    q = np.clip(np.round(y * 32767), -32768, 32767).astype(np.int16)
    return hashlib.md5(q.tobytes()).hexdigest()


def exact_duplicates(train_hashes: Sequence[str], test_hashes: Sequence[str]) -> Dict[str, int]:
    tr = set(train_hashes)
    in_both = sum(h in tr for h in test_hashes)
    return {
        "test_clips": len(test_hashes),
        "test_clips_also_in_train": int(in_both),
        "duplicates_within_train": int(sum(c - 1 for c in Counter(train_hashes).values() if c > 1)),
    }


def near_duplicates(train_feats: np.ndarray, test_feats: np.ndarray, cos_threshold: float = 0.999) -> Dict[str, float]:
    """Share of test clips whose nearest training clip has cosine similarity >= threshold (z-scored features)."""
    from sklearn.neighbors import NearestNeighbors

    mu, sd = train_feats.mean(0), train_feats.std(0) + 1e-8
    a = (train_feats - mu) / sd
    b = (test_feats - mu) / sd
    a /= np.linalg.norm(a, axis=1, keepdims=True) + 1e-12
    b /= np.linalg.norm(b, axis=1, keepdims=True) + 1e-12
    nn = NearestNeighbors(n_neighbors=1, metric="cosine").fit(a)
    dist, _ = nn.kneighbors(b)
    sim = 1.0 - dist[:, 0]
    return {
        "test_clips": int(len(b)),
        "near_duplicate_share": float(np.mean(sim >= cos_threshold)),
        "median_nearest_similarity": float(np.median(sim)),
    }


def name_prefix(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0]
    return _TRAIL.sub("", stem) or stem


def group_by_prefix(paths: Sequence[str]) -> List[str]:
    return [name_prefix(p) for p in paths]


def _natural_key(path: str):
    stem = os.path.splitext(os.path.basename(path))[0]
    return [int(t) if t.isdigit() else t.lower() for t in _NUM.split(stem)]


def group_by_blocks(paths: Sequence[str], labels: Sequence[str], block: int = 50) -> List[str]:
    """Sort each class's files in natural order and put every `block` consecutive files in one group."""
    groups = [""] * len(paths)
    for lab in sorted(set(labels)):
        idx = [i for i, l in enumerate(labels) if l == lab]
        idx.sort(key=lambda i: _natural_key(paths[i]))
        for rank, i in enumerate(idx):
            groups[i] = f"{lab}#blk{rank // block}"
    return groups


# Fime et al. file names look like "1211_16_left.wav": recording 1211, 1-s chunk 16, version "left".
# The plain name ("1211_16.wav") and its _left / _right / _patch versions are four copies of the same second.
_FIME_NAME = re.compile(r"^(\d+)_(\d+)(?:_([A-Za-z]+))?$")


def fime_name_parts(path: str):
    """(recording, chunk, version) from a Fime-style file name, or None if the name does not fit."""
    m = _FIME_NAME.match(os.path.splitext(os.path.basename(path))[0])
    if not m:
        return None
    return m.group(1), m.group(2), (m.group(3) or "plain").lower()


def name_leakage(paths: Sequence[str], train_idx: Sequence[int], test_idx: Sequence[int]) -> Dict[str, object]:
    """How many test clips share a recording, or the very same second, with a training clip (from file names)."""
    parts = [fime_name_parts(p) for p in paths]
    parsed = [i for i, x in enumerate(parts) if x is not None]
    if len(parsed) < 0.9 * len(paths):
        return {"names_parsed_share": len(parsed) / max(1, len(paths))}
    tr_rec = {parts[i][0] for i in train_idx if parts[i]}
    tr_sec = {parts[i][:2] for i in train_idx if parts[i]}
    te = [i for i in test_idx if parts[i]]
    return {
        "names_parsed_share": len(parsed) / len(paths),
        "recordings": len({x[0] for x in parts if x}),
        "versions": dict(Counter(x[2] for x in parts if x)),
        "test_clips": len(te),
        "test_recording_also_in_train_share": float(np.mean([parts[i][0] in tr_rec for i in te])) if te else 0.0,
        "test_second_also_in_train_share": float(np.mean([parts[i][:2] in tr_sec for i in te])) if te else 0.0,
    }


def choose_grouping(paths: Sequence[str], labels: Sequence[str], block: int = 50) -> tuple[List[str], str]:
    """Group by recording id if the names are Fime-style; else by file-name prefix; else blocks of files."""
    parts = [fime_name_parts(p) for p in paths]
    recs = {x[0] for x in parts if x}
    if sum(x is not None for x in parts) >= 0.95 * len(paths) and 10 <= len(recs) <= len(paths) / 3:
        groups = [f"{l}#{x[0]}" if x else f"{l}#?{name_prefix(p)}" for l, x, p in zip(labels, parts, paths)]
        return groups, f"recording id from file name ({len(set(groups))} groups)"
    pref = group_by_prefix(paths)
    n_groups = len(set(pref))
    if n_groups <= len(paths) / 3 and n_groups >= 10:
        return [f"{l}#{p}" for l, p in zip(labels, pref)], f"file-name prefix ({n_groups} groups)"
    blocks = group_by_blocks(paths, labels, block)
    return blocks, f"blocks of {block} consecutively numbered files ({len(set(blocks))} groups)"


SHIFTS = (-3, 0, 3)          # semitones; Fime et al. 2024 pitch-shifted their audio by 3 (Sec. 4.1)


def shift_signatures(y: np.ndarray, sr: int = 16_000) -> np.ndarray:
    """Pitch-shift-aware fingerprint of one clip: a log-frequency (CQT) spectrogram in dB, 12 bins per octave,
    so a pitch shift of 3 semitones is a shift of 3 rows. Returns 3 unit vectors (shift -3, 0, +3).
    Volume scaling does not change it (dB relative to the clip's own maximum).
    Heuristic: two different screams at pitches 3 semitones apart can also match, so the notebook saves the
    best-matching pairs as audio for a person to listen to."""
    import librosa

    c = np.abs(librosa.cqt(np.asarray(y, np.float32), sr=sr, hop_length=512,
                           fmin=librosa.note_to_hz("C2"), n_bins=72, bins_per_octave=12))
    d = np.maximum(librosa.amplitude_to_db(c, ref=np.max), -60.0)
    if d.shape[1] % 2:
        d = d[:, :-1]
    d = 0.5 * (d[:, 0::2] + d[:, 1::2])                  # pool time by 2 to keep vectors small
    out = []
    for s in SHIFTS:
        v = np.roll(d, s, axis=0)[6:66].ravel()
        v = v - v.mean()
        out.append(v / (np.linalg.norm(v) + 1e-12))
    return np.stack(out).astype(np.float32)


def augmentation_groups(signatures: np.ndarray, labels: Sequence[str], base_groups: Sequence[str],
                        corr_threshold: float = 0.85, k: int = 4) -> tuple[List[str], Dict[str, float]]:
    """Merge clips whose shift-aware fingerprints correlate >= threshold (likely augmented copies of the same
    second) into one group, on top of the base grouping. signatures: (n, 3, D) from shift_signatures.
    Union-find over each clip's k nearest neighbours (any shift), same label only."""
    from sklearn.neighbors import NearestNeighbors

    n = len(signatures)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    first_of: Dict[str, int] = {}
    for i, g in enumerate(base_groups):                    # keep the base groups together
        if g in first_of:
            union(first_of[g], i)
        else:
            first_of[g] = i
    labels = list(labels)
    links = 0
    for lab in sorted(set(labels)):
        idx = np.array([i for i, l in enumerate(labels) if l == lab])
        if len(idx) < 2:
            continue
        base = signatures[idx, 1]                          # unshifted
        nn = NearestNeighbors(n_neighbors=min(k + 1, len(idx)), metric="cosine").fit(base)
        for sh in range(signatures.shape[1]):
            dist, nb = nn.kneighbors(signatures[idx, sh])
            for row, (ds, ns) in enumerate(zip(dist, nb)):
                for d, j in zip(ds, ns):
                    if j != row and 1.0 - d >= corr_threshold:
                        union(int(idx[row]), int(idx[j]))
                        links += 1
    roots = [find(i) for i in range(n)]
    sizes = Counter(roots)
    groups = [f"{labels[i]}#aug{roots[i]}" for i in range(n)]
    return groups, {"augmentation_links": links, "groups": len(sizes), "largest_group": max(sizes.values()),
                    "share_in_groups_of_2plus": float(np.mean([sizes[r] > 1 for r in roots]))}


def cross_split_twins(signatures: np.ndarray, train_idx: Sequence[int], test_idx: Sequence[int],
                      corr_threshold: float = 0.85, top: int = 10) -> Dict[str, object]:
    """For each original test clip, its best match in training over shifts -3/0/+3 semitones.
    Returns the share above threshold and the `top` best (test, train, similarity, shift) pairs to listen to."""
    from sklearn.neighbors import NearestNeighbors

    tr, te = np.asarray(list(train_idx)), np.asarray(list(test_idx))
    nn = NearestNeighbors(n_neighbors=1, metric="cosine").fit(signatures[tr, 1])
    best_sim = np.full(len(te), -1.0)
    best_j = np.zeros(len(te), dtype=int)
    best_shift = np.zeros(len(te), dtype=int)
    for sh in range(signatures.shape[1]):
        dist, nb = nn.kneighbors(signatures[te, sh])
        sim = 1.0 - dist[:, 0]
        better = sim > best_sim
        best_sim[better], best_j[better], best_shift[better] = sim[better], nb[better, 0], SHIFTS[sh]
    order = np.argsort(-best_sim)[:top]
    return {"test_clips_with_train_twin_share": float(np.mean(best_sim >= corr_threshold)),
            "threshold": corr_threshold,
            "median_best_similarity": float(np.median(best_sim)),
            "top_pairs": [{"test": int(te[i]), "train": int(tr[best_j[i]]), "similarity": round(float(best_sim[i]), 3),
                           "shift_semitones": int(best_shift[i])} for i in order]}


def group_split(groups: Sequence[str], labels: Sequence[str], test_size: float = 0.3, seed: int = 42):
    """Train/test indices with no group on both sides, stratified by label as far as groups allow."""
    from sklearn.model_selection import StratifiedGroupKFold

    n_splits = max(2, min(int(round(1 / test_size)), len(set(groups))))
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    tr, te = next(sgkf.split(np.zeros(len(labels)), labels, groups))
    return tr, te
