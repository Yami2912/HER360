import os, pathlib, sys
import pytest
from fastapi.testclient import TestClient

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integration" / "api"))
sys.path.insert(0, str(ROOT / "tests" / "pcos_ultrasound"))
from conftest import model_dir, scan_bytes   # noqa: F401  (fixture reused)


@pytest.fixture(scope="module")
def client(model_dir):
    os.environ["HER360_US_MODEL_DIR"] = model_dir
    from healthcare_app import app
    return TestClient(app)


DATES = ["2026-08-01", "2026-08-29", "2026-09-27", "2026-10-25", "2026-11-23"]


def test_health(client):
    r = client.get("/healthcare/health").json()
    assert r["status"] == "ok" and r["ultrasound_model_loaded"] is True


def test_menstrual_analyse_returns_cycle_guidance_and_adapters(client):
    r = client.post("/healthcare/menstrual/analyse", json=dict(user_id="u1", period_start_dates=DATES, age=22)).json()
    assert r["cycle"]["status"] == "success" and r["cycle"]["result"]["next_start_low"]
    assert "items" in r["guidance"] and "logged_cycle_pattern" in r["for_pcos"]


def test_pcos_screen_and_plan(client):
    r = client.post("/healthcare/pcos/screen", json=dict(user_id="u1", age=24, irregular_cycles=True, weight_gain=True,
                                                         excess_hair_growth=True, skin_darkening=False, pimples=True)).json()
    assert r["screen"]["result"]["risk_band"] in ("low", "moderate", "higher") and r["plan"]["items"]


def test_next_question_and_track(client):
    q = client.post("/healthcare/pcos/next-question", json=dict(age=24, answers={})).json()
    assert q["next_question"] and q["band_settled"] is None
    t = client.post("/healthcare/pcos/track", json=dict(history=[
        dict(screened_on="2026-01-10", answers=dict(excess_hair_growth=False), risk_band="low"),
        dict(screened_on="2026-07-10", answers=dict(excess_hair_growth=True), risk_band="moderate")])).json()
    assert t["band_change"] == "up" and "new_hair_growth_see_doctor" in t["alerts"]


def test_scan_upload_then_summary(client):
    s = client.post("/healthcare/pcos/scan", files={"file": ("scan.png", scan_bytes(follicles=25), "image/png")},
                    data=dict(user_id="u1", age="27", age_at_first_period="12")).json()
    assert s["status"] == "success" and s["result"]["ultrasound_finding"] == "pcom_pattern_likely"
    irregular = ["2026-03-01", "2026-05-20", "2026-06-10", "2026-09-15", "2026-10-02", "2026-12-01"]
    sm = client.post("/healthcare/pcos/summary", json=dict(user_id="u1", age=27, age_at_first_period=12,
                     period_start_dates=irregular, pcos_answers=dict(excess_hair_growth=False, pimples=False),
                     ultrasound_envelope=s)).json()
    assert sm["status"] == "success" and sm["result"]["features"]["ovarian_morphology"] == "present"
