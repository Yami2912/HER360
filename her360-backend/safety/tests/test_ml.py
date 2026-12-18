"""Rules for the shared ML code: features, alarm vote, false-alarm counting, calibration, leakage checks."""
import numpy as np
import pytest

from safety.ml import alarm as AL
from safety.ml import audio_features as AF
from safety.ml import leakage as LK


# ---------- features ----------
def test_windows_cover_audio_with_half_second_hop():
    assert AF.frame_windows(np.zeros(AF.SR * 10)).shape == (19, AF.WIN)   # 10 s -> 19 windows
    assert AF.frame_windows(np.zeros(AF.SR // 2)).shape == (1, AF.WIN)    # short clip -> one padded window


def test_feature_shapes():
    w = np.random.default_rng(0).standard_normal(AF.WIN).astype(np.float32) * 0.1
    assert AF.mfcc_stats(w).shape == (160,)
    assert AF.logmel(w).shape == (64, 101)


def test_mix_at_snr_hits_target():
    rng = np.random.default_rng(1)
    bg = (rng.standard_normal(AF.SR * 4) * 0.05).astype(np.float32)
    ev = (rng.standard_normal(AF.SR) * 0.3).astype(np.float32)
    out = AF.mix_at_snr(bg, ev, AF.SR, 5.0)
    added = out[AF.SR:2 * AF.SR] - bg[AF.SR:2 * AF.SR]
    snr = 20 * np.log10(AF.rms(added) / AF.rms(bg[AF.SR:2 * AF.SR]))
    assert abs(snr - 5.0) < 0.1


# ---------- alarm rule ----------
RULE = AL.AlarmRule(threshold=0.5, k=3, n=4, refractory_s=10.0)


def test_one_loud_window_does_not_alarm():
    assert AL.alarm_times([0.1, 0.9, 0.1, 0.1, 0.1], RULE) == []


def test_three_of_four_windows_alarm():
    assert len(AL.alarm_times([0.1, 0.9, 0.9, 0.2, 0.9, 0.1], RULE)) == 1


def test_refractory_merges_one_long_scream_into_one_alarm():
    assert len(AL.alarm_times([0.9] * 18, RULE)) == 1          # ~9.5 s of scream
    assert len(AL.alarm_times([0.9] * 30, RULE)) == 2          # ~15.5 s: second alarm after 10 s


def test_false_alarm_rate_per_hour():
    streams = [[0.9] * 4 + [0.0] * 15] + [[0.0] * 19] * 9     # 10 clips of 10 s, one alarm
    st = AL.false_alarm_stats(streams, RULE)
    assert st["n_alarms"] == 1 and st["clips_flagged"] == 1
    assert st["fa_per_hour"] == pytest.approx(1 / (100 / 3600))


def test_calibration_respects_budget_and_prefers_sensitive_threshold():
    rng = np.random.default_rng(0)
    streams = [rng.uniform(0, 0.7, 40).tolist() for _ in range(200)]
    rule = AL.calibrate_threshold(streams, budget_fa_per_hour=5.0, k=3, n=4)
    assert AL.false_alarm_stats(streams, rule)["fa_per_hour"] <= 5.0
    lower = AL.AlarmRule(round(rule.threshold - 0.005, 4), 3, 4, 10.0)
    if rule.threshold > 0.05:
        assert AL.false_alarm_stats(streams, lower)["fa_per_hour"] > 5.0


def test_event_detection_window():
    s = [0.0] * 10 + [0.9] * 6 + [0.0] * 10                  # event at 5 s to 8 s
    assert AL.event_detected(s, RULE, 5.0, 8.0)
    assert not AL.event_detected(s, RULE, 20.0, 23.0)


# ---------- leakage ----------
def test_exact_duplicates_found_across_splits():
    a = np.ones(AF.WIN, np.float32) * 0.1
    b = np.ones(AF.WIN, np.float32) * 0.2
    res = LK.exact_duplicates([LK.audio_hash(a), LK.audio_hash(b)], [LK.audio_hash(a.copy())])
    assert res["test_clips_also_in_train"] == 1


def test_prefix_grouping_and_block_fallback():
    named = [f"rec{r}_{i}.wav" for r in range(12) for i in range(5)]
    g, how = LK.choose_grouping(named, ["women"] * len(named))
    assert "prefix" in how and len(set(g)) == 12
    numbered = [f"women ({i}).wav" for i in range(1, 201)]
    g, how = LK.choose_grouping(numbered, ["women"] * 200, block=50)
    assert "blocks" in how and len(set(g)) == 4
    assert g[0] == g[1]                                         # women (1) and (2) share a block


def test_group_split_keeps_groups_on_one_side():
    groups = [f"g{i // 10}" for i in range(400)]
    labels = [int((i // 10) % 2) for i in range(400)]
    tr, te = LK.group_split(groups, labels, 0.3, seed=1)
    assert not ({groups[i] for i in tr} & {groups[i] for i in te})


def _harmonic(f0, seed):
    r = np.random.default_rng(seed)
    t = np.arange(AF.SR) / AF.SR
    f = f0 * (1 + 0.03 * np.sin(2 * np.pi * 5 * t))
    ph = 2 * np.pi * np.cumsum(f) / AF.SR
    y = sum(np.sin(k * ph) / k for k in range(1, 6)) * (0.5 + 0.5 * np.abs(np.sin(2 * np.pi * r.uniform(0.5, 3) * t)))
    return (y / np.abs(y).max() * 0.5 + 0.02 * r.standard_normal(AF.SR)).astype(np.float32)


def test_fingerprint_matches_volume_and_pitch_shifted_copies():
    import librosa
    y = _harmonic(400, 1)
    s = LK.shift_signatures(y)
    louder = LK.shift_signatures(0.3 * y)
    shifted = LK.shift_signatures(librosa.effects.pitch_shift(y, sr=AF.SR, n_steps=3))
    other = LK.shift_signatures(_harmonic(900, 2))
    assert float(s[1] @ louder[1]) > 0.99
    assert float(s[1] @ shifted[1]) < 0.5                         # plain comparison misses the shifted copy
    assert max(float(s[1] @ shifted[k]) for k in range(3)) > 0.8  # shift-aware comparison finds it
    assert max(float(s[1] @ other[k]) for k in range(3)) < 0.8


def test_augmented_copies_found_across_splits_and_grouped():
    import librosa
    base = [_harmonic(f, i) for i, f in enumerate([300, 450, 700, 1000])]
    copies = [librosa.effects.pitch_shift(b, sr=AF.SR, n_steps=3) for b in base]
    sig = np.stack([LK.shift_signatures(c) for c in base + copies])
    twins = LK.cross_split_twins(sig, list(range(4)), list(range(4, 8)), corr_threshold=0.8)
    assert twins["test_clips_with_train_twin_share"] == 1.0
    assert all(p["test"] - p["train"] == 4 for p in twins["top_pairs"])
    groups, _ = LK.augmentation_groups(sig, ["women"] * 8, [f"g{i}" for i in range(8)], corr_threshold=0.8)
    assert all(groups[i] == groups[i + 4] for i in range(4))


def test_fime_names_group_by_recording_and_report_leakage():
    paths = [f"/d/{r}_{c}{v}.wav" for r in (1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010, 1011, 1012)
             for c in range(3) for v in ("", "_left", "_right", "_patch")]
    labels = ["women"] * len(paths)
    assert LK.fime_name_parts(paths[1]) == ("1001", "0", "left")
    groups, how = LK.choose_grouping(paths, labels)
    assert how.startswith("recording id") and len(set(groups)) == 12
    # put the plain copies in test and the rest in train: every test second has a twin in training
    te = [i for i, p in enumerate(paths) if p.endswith(f"{p.split('/')[-1].split('_')[1].split('.')[0]}.wav")]
    tr = [i for i in range(len(paths)) if i not in te]
    r = LK.name_leakage(paths, tr, te)
    assert r["test_second_also_in_train_share"] == 1.0 and r["versions"]["left"] == 36


def test_integer_scale_float_wav_is_rescaled(tmp_path):
    import soundfile as sf
    y = 0.08 * np.sin(2 * np.pi * 440 * np.arange(16000) / 16000)
    p = tmp_path / "int_scale.wav"
    sf.write(p, (y * 32768).astype(np.float32), 16000, subtype="FLOAT")   # how the Fime files appear to be stored
    z = AF.load_audio(str(p))
    assert abs(AF.rms(z) - AF.rms(y)) < 1e-3
    q = tmp_path / "normal.wav"; sf.write(q, y, 16000)
    assert abs(AF.rms(AF.load_audio(str(q))) - AF.rms(y)) < 1e-3
