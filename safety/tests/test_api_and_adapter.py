"""API routes (envelope shape, audio scoring, walk flow) and the Coordinator adapter's privacy rules."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from safety.backend import safety_api
from safety.backend.safety_app import app
from safety.integration import safety_coordinator_adapter as AD

from .conftest import calm, scream, wav_bytes

ENVELOPE_KEYS = {"user_id", "feature", "status", "data_quality", "result", "warnings", "generated_at", "version"}
FRIEND = {"name": "Riya", "phone": "+91 98765 43210"}


@pytest.fixture
def client(model_dir, clock):
    safety_api.reset(model_dir=model_dir, clock=clock)
    return TestClient(app)


def test_health_reports_model(client):
    h = client.get("/safety/health").json()
    assert h["audio_model_loaded"] and h["demo_mode"]


def test_scream_file_would_alert_and_calm_file_would_not(client):
    r = client.post("/safety/audio/score", files={"file": ("s.wav", wav_bytes(scream(4)), "audio/wav")}).json()
    assert set(r) == ENVELOPE_KEYS and r["status"] == "success" and r["result"]["would_alert"]
    r = client.post("/safety/audio/score", files={"file": ("c.wav", wav_bytes(calm(6)), "audio/wav")}).json()
    assert not r["result"]["would_alert"]


def test_audio_at_other_sample_rate_is_resampled(client):
    import librosa
    y = librosa.resample(scream(4), orig_sr=16000, target_sr=44100)
    r = client.post("/safety/audio/score", files={"file": ("s.wav", wav_bytes(y, 44100), "audio/wav")}).json()
    assert r["result"]["would_alert"]


def test_unreadable_audio_is_an_error_envelope(client):
    r = client.post("/safety/audio/score", files={"file": ("x.wav", b"not audio", "audio/wav")}).json()
    assert r["status"] == "error" and r["warnings"][0]["code"] == "AUDIO_UNREADABLE"


def test_walk_flow_through_api(client, clock):
    start = client.post("/safety/walk/start", json={"user_id": "u1", "display_name": "Asha", "destination_label": "Home",
                                                    "eta_minutes": 20, "contacts": [FRIEND],
                                                    "start_fix": {"lat": 18.52, "lon": 73.85}}).json()
    wid = start["result"]["walk_id"]
    assert start["result"]["state"] == "active"
    r = client.post(f"/safety/walk/{wid}/audio", files={"file": ("c.wav", wav_bytes(calm(3)), "audio/wav")}).json()
    assert r["result"]["state"] == "active"
    r = client.post(f"/safety/walk/{wid}/audio", files={"file": ("s.wav", wav_bytes(scream(3)), "audio/wav")}).json()
    assert r["result"]["state"] == "countdown" and r["result"]["screen_message"] == "Check-in pending"
    clock.advance(seconds=11)
    r = client.get(f"/safety/walk/{wid}").json()
    assert r["result"]["state"] == "alerted" and r["result"]["contacts_notified"] == 1
    assert "scream" not in str(r).lower()


def test_unknown_walk(client):
    r = client.get("/safety/walk/nope").json()
    assert r["status"] == "error" and r["warnings"][0]["code"] == "WALK_NOT_FOUND"


def test_sos_to_emergency_number_is_refused(client):
    r = client.post("/safety/sos", json={"user_id": "u1", "contacts": [{"name": "Police", "phone": "112"}]}).json()
    assert r["status"] == "error" and r["warnings"][0]["code"] == "EMERGENCY_NUMBER_BLOCKED"


def test_image_abuse_help_differs_for_minors(client):
    adult = client.get("/safety/help/image-abuse", params={"age": 22}).json()["result"]
    minor = client.get("/safety/help/image-abuse", params={"age": 16}).json()["result"]
    keys_adult = {s["key"] for s in adult["steps"]}
    keys_minor = {s["key"] for s in minor["steps"]}
    assert "stopncii" in keys_adult and "stopncii" not in keys_minor       # StopNCII is for 18+
    assert "tell_trusted_adult" in keys_minor
    assert adult["needs_expert_review"] and adult["never_upload_images"]


def test_walk_without_model_falls_back_to_eta_only(tmp_path, clock):
    safety_api.reset(model_dir=str(tmp_path), clock=clock)               # empty folder: no model
    c = TestClient(app)
    r = c.post("/safety/walk/start", json={"user_id": "u1", "destination_label": "Home", "eta_minutes": 10,
                                           "contacts": [FRIEND]}).json()
    assert r["warnings"][0]["code"] == "AUDIO_OFF"


# ---------- adapter ----------
def test_coordinator_format_hides_links_and_location(client):
    wid = client.post("/safety/sos", json={"user_id": "u1", "contacts": [FRIEND],
                                           "fix": {"lat": 18.52, "lon": 73.85}}).json()["result"]["walk_id"]
    env = client.get(f"/safety/walk/{wid}").json()
    out = AD.to_coordinator_format(env)
    assert out["submodule"] == "Safety" and out["source"]["contract_version"] == "coordinator-draft-0.1"
    assert "maps.google" not in str(out) and "track" not in str(out) and "18.52" not in str(out)


def test_context_flows_to_other_modules(client):
    client.post("/safety/sos", json={"user_id": "u1", "contacts": [FRIEND]})
    env = client.get("/safety/context/u1").json()
    assert AD.to_career_inputs(env) == {"safety_commute_risk": "unknown", "safety_support_mode": True}
    assert AD.to_finance_inputs(env) == {"safety_recent_event": True}
    assert "offer_gentle_check_in" in AD.to_coordinator_format(env)["recommendations"]


def test_paused_context_passes_nothing(client):
    safety_api.SERVICE.paused_users.add("u2")
    env = client.get("/safety/context/u2").json()
    assert env["status"] == "paused"
    assert AD.to_career_inputs(env) == {} and AD.to_coordinator_format(env)["details"] == {}
    assert AD.to_coordinator_format(env)["flags"] == []


def test_v3_two_stage_scorer(tmp_path):
    """A tiny v3 export (log-mel summary as stage 2): silence scores 0; the gate follows stage 1."""
    import json, joblib
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from safety.backend.scorer import AudioScorer, melstats
    from safety.ml import audio_features as AF
    rng = np.random.default_rng(0)
    t = np.arange(AF.SR) / AF.SR
    hi = [0.3 * np.sin(2 * np.pi * rng.uniform(1500, 2500) * t) for _ in range(30)]
    lo = [0.3 * np.sin(2 * np.pi * rng.uniform(100, 300) * t) for _ in range(30)]
    W = np.stack(hi + lo).astype(np.float32)
    y_dis = np.array([1] * 30 + [0] * 30)
    s1 = RandomForestClassifier(50, random_state=0).fit(AF.batch_features(W, "mfcc_plus", normalize=True), y_dis)
    s2 = LogisticRegression(max_iter=1000).fit(np.stack([melstats(w) for w in W]), np.where(y_dis == 1, 0, 3))
    joblib.dump(s1, tmp_path / "stage1_rf.joblib"); joblib.dump(s2, tmp_path / "stage2_lr.joblib")
    rule = {"threshold": 0.5, "k": 3, "n": 4, "refractory_s": 10.0, "t1": 0.5}
    cfg = {"version": "v3", "classes": ["scream", "cry", "laugh", "speech", "other"], "distress": ["scream", "cry"],
           "embedding": "melstats", "stage1_model": "stage1_rf.joblib", "stage2_model": "stage2_lr.joblib",
           "rules": {"two-stage@5": rule, "stage 1 only@5": rule}, "default": {"method": "two-stage", "budget_per_hour": 5}}
    (tmp_path / "alarm_config.json").write_text(json.dumps(cfg))
    sc = AudioScorer(str(tmp_path))
    assert sc.method == "two-stage" and sc.rule.k == 3
    loud_hi = np.tile(hi[0], 3).astype(np.float32)
    assert min(sc.score_array(loud_hi)) > 0.5
    assert max(sc.score_array(np.zeros(3 * AF.SR, np.float32))) == 0.0
    assert max(sc.score_array(np.tile(lo[0], 3).astype(np.float32))) < 0.5
