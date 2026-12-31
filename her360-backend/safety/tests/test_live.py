"""Live detection: help words, personal background calibration and scream enrolment, live API routes."""
import io

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from safety.backend import safety_api
from safety.backend.live import LiveDetector, match_help_words
from safety.backend.safety_app import app
from safety.ml import audio_features as AF

SR = AF.SR


def tone(f, sec, amp=0.3, seed=0):
    t = np.arange(int(sec * SR)) / SR
    return (amp * np.sin(2 * np.pi * f * t) + 0.003 * np.random.default_rng(seed).standard_normal(len(t))).astype(np.float32)


def wav(y):
    b = io.BytesIO(); sf.write(b, y, SR, format="WAV"); return b.getvalue()


class FakeScorer:
    """Stands in for AudioScorer with YAMNet: 'general' = how high-pitched; emb = log-mel summary."""
    def analyze(self, y):
        w = AF.frame_windows(y)
        emb = np.stack([np.concatenate([m.mean(1), m.std(1)]) for m in (AF.logmel(AF.normalize_rms(x)) for x in w)])
        cent = np.array([float(np.argmax(AF.logmel(x).mean(1))) / 64 for x in w])
        q = AF.quiet_mask(w)
        return {"general": np.where(q, 0, 0.3 * cent), "audioset": np.zeros(len(w)), "emb": emb,
                "rms": np.array([AF.rms(x) for x in w]), "quiet": q, "label": ["x"] * len(w),
                "centroid": AF.spectral_centroid_hz(w)}


@pytest.mark.parametrize("text,hit", [("please help me", "help me"), ("bachao bachao", "bachao"), ("मुझे छोड़ो", "मुझे छोड़ो"),
                                      ("koi hai?", "koi hai"), ("that was helpful", None), ("see you at home", None)])
def test_help_words(text, hit):
    assert match_help_words(text) == hit


def test_background_then_scream_enrolment():
    live = LiveDetector(FakeScorer())
    bg = tone(300, 30, amp=0.02)
    p = live.calibrate_background("u", bg)
    assert p["background_false_alarms"] == 0 and p["rule"]["threshold"] >= 0.35
    r = live.enroll_scream("u", tone(2000, 3, amp=0.5))
    assert r["enrolled"] and r["would_trigger"] and r["screams_enrolled"] == 2
    again = live.score("u", tone(2050, 2, amp=0.5, seed=3))
    assert again["peak"]["personal"] > 0.5
    quiet_same = live.score("u", tone(2000, 2, amp=0.02))          # same pitch but not louder than background
    assert quiet_same["peak"]["personal"] == 0.0
    assert live.score("u", bg)["peak"]["combined"] < live.profile("u").rule.threshold
    assert live.score("u", tone(300, 2, amp=0.5))["peak"]["personal"] == 0.0      # loud but low-pitched: not her scream


@pytest.fixture
def api(model_dir, clock):
    safety_api.reset(model_dir=model_dir, clock=clock)
    return TestClient(app)


def _walk(api, uid="lv"):
    api.put(f"/safety/contacts/{uid}", json={"contacts": [{"name": "Riya", "phone": "+91 98765 43210"}]})
    return api.post("/safety/walk/start", json={"user_id": uid, "destination_label": "Home", "eta_minutes": 20}).json()["result"]["walk_id"]


def test_help_word_starts_countdown_without_saying_why(api):
    wid = _walk(api)
    r = api.post(f"/safety/walk/{wid}/speech", json={"text": "okay walking now"}).json()
    assert r["result"]["state"] == "active"
    r = api.post(f"/safety/walk/{wid}/speech", json={"text": "help me please"}).json()
    assert r["result"]["state"] == "countdown" and "help" not in str(r["result"]).lower()


def test_live_audio_chunks_and_personal_routes(api):
    wid = _walk(api, "lv2")
    for _ in range(3):
        r = api.post(f"/safety/walk/{wid}/audio", files={"file": ("c.wav", wav(tone(300, 1, 0.02)), "audio/wav")}).json()
    assert r["result"]["state"] == "active" and "live" in r["result"]
    assert r["result"]["live"]["vote"] == "3/4"      # no YAMNet here: the model's own calibrated rule
    assert len(safety_api.TAILS[wid]) == SR // 2
    short = api.post("/safety/personal/lv2/background", files={"file": ("b.wav", wav(tone(300, 3, 0.02)), "audio/wav")}).json()
    assert short["warnings"][0]["code"] == "TOO_SHORT"
    ok = api.post("/safety/personal/lv2/background", files={"file": ("b.wav", wav(tone(300, 20, 0.02)), "audio/wav")}).json()
    assert ok["status"] == "success" and ok["result"]["background_seconds"] == 20.0
    s = api.post("/safety/personal/lv2/scream", files={"file": ("s.wav", wav(tone(2000, 3, 0.5)), "audio/wav")}).json()
    assert s["status"] == "success" and "would_trigger" in s["result"]       # no YAMNet in tests: threshold check only
    pr = api.post("/safety/live/score", data={"user_id": "lv2"}, files={"file": ("c.wav", wav(tone(300, 1, 0.02)), "audio/wav")}).json()
    assert pr["status"] == "success" and "would_alarm" in pr["result"]
    assert api.get("/safety/demo").status_code == 200
    assert api.delete("/safety/personal/lv2").json()["result"]["background_seconds"] == 0


def test_background_from_phone_format_and_long_file(api, tmp_path):
    import shutil, subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    src, m4a = tmp_path / "walk.wav", tmp_path / "walk.m4a"
    sf.write(src, tone(300, 700, 0.02), SR)                                # 11.7 minutes
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:a", "aac", str(m4a)], check=True)
    r = api.post("/safety/personal/lv3/background", files={"file": ("walk.m4a", m4a.read_bytes(), "audio/mp4")}).json()
    assert r["status"] == "success" and r["result"]["background_seconds"] == 600.0


@pytest.mark.parametrize("text,hit", [("help help", True), ("हेल्प हेल्प", True), ("मदत करा", True), ("सोडा सोडा", True),
                                      ("मला सोडा", True), ("एक सोडा पाणी द्या", False), ("he helped me", False)])
def test_help_words_hindi_marathi(text, hit):
    assert bool(match_help_words(text)) is hit


def test_same_help_word_works_again_after_cancel(api):
    wid = _walk(api, "again")
    for _ in range(3):
        assert api.post(f"/safety/walk/{wid}/speech", json={"text": "help help"}).json()["result"]["state"] == "countdown"
        assert api.post(f"/safety/walk/{wid}/cancel").json()["result"]["state"] == "active"


def test_talking_is_not_a_scream():
    from safety.backend.scorer import is_talking
    # speech, distress: loud talking; scream; scream while people talk; street
    assert is_talking([0.9, 0.05, 0.7, 0.05], [0.01, 0.7, 0.3, 0.0]).tolist() == [True, False, False, False]

    class Talk(FakeScorer):
        hears_talking = True
        def analyze(self, y):
            a = super().analyze(y); n = len(a["general"])
            return {**a, "talking": np.ones(n, bool), "general": np.zeros(n)}
    live = LiveDetector(Talk())
    live.enroll_scream("t", tone(2000, 3, amp=0.5))
    assert live.score("t", tone(2000, 2, amp=0.5))["peak"]["personal"] == 0.0


def test_tuning_survives_restart_and_reset_deletes_it():
    a = LiveDetector(FakeScorer())
    a.calibrate_background("keep", tone(300, 30, amp=0.02)); a.enroll_scream("keep", tone(2000, 3, amp=0.5))
    b = LiveDetector(FakeScorer())                                   # the server restarted
    assert b.profile("keep").to_dict() == a.profile("keep").to_dict()
    y = tone(2050, 2, amp=0.5, seed=3)
    assert np.allclose(b.score("keep", y)["combined"], a.score("keep", y)["combined"])

    class Other(FakeScorer):
        version = "another model"
    assert not LiveDetector(Other()).profile("keep").scream_embs     # tuning of another detector is not reused
    b.reset("keep")
    assert not LiveDetector(FakeScorer()).profile("keep").scream_embs
