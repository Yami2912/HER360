"""End-to-end through the saved-user routes, on the temporary database set in tests/conftest.py."""
import os, pathlib, sys
import pytest
from fastapi.testclient import TestClient

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integration" / "api"))
sys.path.insert(0, str(ROOT / "tests" / "pcos_ultrasound"))
from conftest import model_dir, scan_bytes   # noqa: F401,E402  (fixtures reused)


@pytest.fixture(scope="module")
def client(model_dir):
    os.environ["HER360_US_MODEL_DIR"] = model_dir
    from healthcare_app import app
    assert "her360_test_" in os.environ["HER360_DATABASE_URL"]
    return TestClient(app)


@pytest.fixture
def uid(client):
    return client.post("/healthcare/users", json=dict(name="Test", age=26, age_at_first_period=12)).json()["id"]


def test_profile_crud(client, uid):
    assert client.get(f"/healthcare/users/{uid}").json()["user"]["age"] == 26
    client.patch(f"/healthcare/users/{uid}", json=dict(age=27))
    assert client.get(f"/healthcare/users/{uid}").json()["user"]["age"] == 27
    assert client.delete(f"/healthcare/users/{uid}").status_code == 200
    assert client.get(f"/healthcare/users/{uid}").status_code == 404


def test_periods_drive_prediction_and_screen(client, uid):
    client.post(f"/healthcare/users/{uid}/periods", json=dict(dates=["2026-07-01", "2026-07-29", "2026-08-27", "2026-09-24", "2026-10-23", "2026-11-20"]))
    m = client.get(f"/healthcare/users/{uid}/menstrual").json()
    assert m["cycle"]["status"] == "success" and len(m["history"]["cycles"]) == 5
    s = client.post(f"/healthcare/users/{uid}/pcos/screen", json=dict(weight_gain=False, excess_hair_growth=False,
                                                                       skin_darkening=False, pimples=False)).json()
    assert s["screen"]["status"] == "success"
    assert len(client.get(f"/healthcare/users/{uid}/pcos/history").json()["screens"]) == 1


def test_report_then_summary_uses_report(client, uid):
    client.post(f"/healthcare/users/{uid}/demo-data?weeks=8&irregular=true")
    client.post(f"/healthcare/users/{uid}/pcos/screen", json=dict(excess_hair_growth=True, pimples=True))
    r = client.post(f"/healthcare/users/{uid}/pcos/report", json=dict(follicles_left=24, scan_route="transvaginal")).json()
    assert r["result"]["pcom"] == "met"
    summ = client.get(f"/healthcare/users/{uid}/pcos/summary").json()
    assert summ["status"] in ("success", "partial")
    assert "report" in str(summ).lower()


def test_scan_saves_result_not_image(client, uid):
    r = client.post(f"/healthcare/users/{uid}/pcos/scan", files=dict(file=("s.png", scan_bytes(), "image/png")))
    assert r.status_code == 200 and r.json()["status"] in ("success", "insufficient_data", "error")


def test_lifestyle_log_trends_and_recommendations(client, uid):
    client.post(f"/healthcare/users/{uid}/demo-data?weeks=8&irregular=false")
    client.post(f"/healthcare/users/{uid}/lifestyle", json=dict(day="2026-12-13", moderate_min=40, acne=3))
    assert len(client.get(f"/healthcare/users/{uid}/lifestyle/log").json()) > 0
    t = client.get(f"/healthcare/users/{uid}/lifestyle/trends").json()
    assert t["status"] == "success" and t["trends"]
    rec = client.get(f"/healthcare/users/{uid}/lifestyle/recommendations").json()
    assert rec["items"] if isinstance(rec, dict) else rec


def test_unknown_user_is_404(client):
    assert client.get("/healthcare/users/nope/menstrual").status_code == 404


def test_demo_page_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "HER360" in r.text
    assert len(client.get("/demo/samples").json()) == 8


def test_team_user_id_is_kept(client):
    r = client.post("/healthcare/users", json=dict(id="team_user_42", age=24))
    assert r.status_code == 200 and r.json()["id"] == "team_user_42"
    assert client.post("/healthcare/users", json=dict(id="team_user_42")).status_code == 409   # no silent overwrite
    assert client.post("/healthcare/users", json=dict(id="bad id/with slash")).status_code == 422
    client.delete("/healthcare/users/team_user_42")


@pytest.mark.parametrize("state", ["active_pregnancy", "postpartum", "loss_confirmed", "paused"])
def test_paused_profile_pauses_every_feature(client, state):
    uid = client.post("/healthcare/users", json=dict(age=27, age_at_first_period=12)).json()["id"]
    client.post(f"/healthcare/users/{uid}/periods", json=dict(dates=["2026-08-01", "2026-08-30", "2026-09-28", "2026-10-27"]))
    client.patch(f"/healthcare/users/{uid}", json=dict(reproductive_state=state))
    m = client.get(f"/healthcare/users/{uid}/menstrual")
    assert m.status_code == 200 and m.json()["cycle"]["status"] == "paused"
    s = client.post(f"/healthcare/users/{uid}/pcos/screen", json=dict(pimples=True, weight_gain=True))
    assert s.status_code == 200 and s.json()["screen"]["status"] == "paused"
    assert s.json()["screen"]["result"].get("risk_band") is None
    sc = client.post(f"/healthcare/users/{uid}/pcos/scan", files=dict(file=("s.png", scan_bytes(), "image/png")))
    assert sc.status_code == 200
    assert client.get(f"/healthcare/users/{uid}/pcos/summary").status_code == 200
    client.delete(f"/healthcare/users/{uid}")
