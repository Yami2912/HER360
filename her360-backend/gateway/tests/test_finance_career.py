"""Finance and Career through the gateway. Needs PostgreSQL (Finance and Career use PostgreSQL-only column types):
set TEST_DATABASE_URL to an EMPTY test database. Starts the REAL Finance server and a Career test stand-in
(Career's real saved-data routes and synergy rules; its AI models replaced by fixed answers)."""
import os, subprocess, sys, time, urllib.request, uuid, pathlib
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="Finance/Career tests need TEST_DATABASE_URL pointing at a PostgreSQL test database")
ROOT = pathlib.Path(__file__).resolve().parents[2]
FIN_PORT, CAR_PORT = 18001, 18002


@pytest.fixture(scope="module", autouse=True)
def services():
    from gateway import config, services as svc
    svc.URLS["finance"] = f"http://127.0.0.1:{FIN_PORT}"
    svc.URLS["career"] = f"http://127.0.0.1:{CAR_PORT}"
    env = dict(os.environ, DATABASE_URL=os.environ["TEST_DATABASE_URL"])
    procs = [subprocess.Popen([sys.executable, str(ROOT / "services" / "finance_server.py"), str(FIN_PORT)], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
             subprocess.Popen([sys.executable, str(ROOT / "gateway" / "tests" / "career_test_server.py"), str(CAR_PORT)],
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]
    for port in (FIN_PORT, CAR_PORT):
        for _ in range(90):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2); break
            except Exception:
                time.sleep(1)
        else:
            pytest.fail(f"service on port {port} did not start")
    yield
    for p in procs:
        p.terminate()


PROFILE = {"state": "Maharashtra", "employment_status": "student", "monthly_income_range": "below_10000",
           "financial_goals": ["save_money", "borrow_or_fund"]}


def test_finance_needs_login_and_a_profile(client, user):
    uid, H = user
    assert client.get("/finance/me/recommendations").status_code == 401
    assert client.get("/finance/me/recommendations", headers=H).status_code == 404     # no profile yet


def test_finance_profile_and_recommendations_are_mine(client, user):
    uid, H = user
    r = client.post("/finance/me/profile", json=PROFILE, headers=H)
    assert r.status_code == 201 or r.status_code == 200, r.text
    pid = r.json()["profile_id"]
    assert client.get("/finance/me/profile", headers=H).json()["finance_profile_id"] == pid
    rec = client.get("/finance/me/recommendations", headers=H)
    assert rec.status_code == 200, rec.text
    assert client.get("/finance/opportunities", headers=H).status_code == 200


def test_finance_age_comes_from_the_account(client):
    """The account says born 2000 -> age 26. Finance's pilot is 16-40, so an account aged 45 is refused by Finance."""
    r = client.post("/auth/signup", json=dict(email=f"f{uuid.uuid4().hex[:6]}@her360.test", password="a-long-password",
                                              date_of_birth="1980-01-01"))
    H = {"Authorization": "Bearer " + r.json()["token"]}
    assert client.post("/finance/me/profile", json=PROFILE, headers=H).status_code == 400


def test_documents_only_open_for_their_owner(client, user):
    uid, H = user
    client.post("/finance/me/profile", json=PROFILE, headers=H)
    up = client.post("/finance/me/documents", files={"file": ("aadhaar.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")}, headers=H)
    assert up.status_code in (200, 201), up.text
    did = up.json()["document_id"]
    assert client.get(f"/finance/me/documents/{did}", headers=H).status_code == 200
    other = client.post("/auth/signup", json=dict(email=f"o{uuid.uuid4().hex[:6]}@her360.test", password="a-long-password",
                                                  date_of_birth="2000-01-01")).json()["token"]
    assert client.get(f"/finance/me/documents/{did}", headers={"Authorization": "Bearer " + other}).status_code == 404


def test_career_saved_data_uses_my_career_number(client, user):
    uid, H = user
    r = client.post("/career/me/profile", json={"summary_text": "BSc maths, 3 years break", "core_skills": ["Mathematics"],
                                                "software_tools": ["Excel"], "weekly_hours": 6}, headers=H)
    assert r.status_code == 200, r.text
    me = client.get("/career/me/profile", headers=H).json()
    assert me["summary_text"].startswith("BSc maths")
    other = client.post("/auth/signup", json=dict(email=f"c{uuid.uuid4().hex[:6]}@her360.test", password="a-long-password",
                                                  date_of_birth="2000-01-01")).json()["token"]
    assert client.get("/career/me/profile", headers={"Authorization": "Bearer " + other}).status_code == 404


def test_roadmap_ownership(client, user):
    uid, H = user
    s = client.post("/career/me/roadmaps", json={"onet_soc_code": "15-2051.00", "title": "Data Scientists",
                                                 "hybrid_score": 0.8, "roadmap_data": {"phases": []}}, headers=H)
    assert s.status_code == 200, s.text
    rid = client.get("/career/me/roadmaps", headers=H).json()["roadmaps"][0]["roadmap_id"]
    other = client.post("/auth/signup", json=dict(email=f"r{uuid.uuid4().hex[:6]}@her360.test", password="a-long-password",
                                                  date_of_birth="2000-01-01")).json()["token"]
    assert client.delete(f"/career/me/roadmaps/{rid}", headers={"Authorization": "Bearer " + other}).status_code == 404
    assert client.delete(f"/career/me/roadmaps/{rid}", headers=H).status_code == 200


def test_healthcare_and_finance_context_reach_career(client, user):
    uid, H = user
    base = dict(summary_text="I studied commerce and want to restart my career", weekly_hours=12)
    r = client.post("/career/recommend", json=base, headers=H).json()
    assert r["cross_module_context_used"] == {"stress_level": "low", "recovery_mode": False,
                                              "monthly_upskilling_budget_inr": None, "financial_runway_months": None}
    # high stress from Mental Health -> Career slows the pace
    client.post("/mental-health/support-plan", json=dict(user_text="I am extremely stressed, cannot sleep and cannot work",
                stress_intensity_0_10=9, functional_impact_0_10=8), headers=H)
    # postpartum (shared reproductive state) -> recovery mode, with no reason passed on
    client.put("/integrated/me/reproductive-state", json=dict(reproductive_state="postpartum"), headers=H)
    r2 = client.post("/career/recommend", json=base, headers=H).json()
    ctx = r2["cross_module_context_used"]
    assert ctx["recovery_mode"] is True and "postpartum" not in str(ctx)
    assert r2["synergy"]["effective_weekly_hours"] < 12
    assert r2["coordinator"]["submodule"] == "Career"


def test_safety_support_mode_reaches_career_without_details(client, user):
    from safety.backend import safety_api
    uid, H = user
    base = dict(summary_text="I studied commerce and want to restart my career", weekly_hours=12)
    assert client.post("/career/recommend", json=base, headers=H).json()["cross_module_context_used"]["recovery_mode"] is False
    client.put("/safety/contacts/" + uid, json={"contacts": [{"name": "Mum", "phone": "+919800000000"}]}, headers=H)
    s = client.post("/safety/sos", json={"user_id": uid}, headers=H)
    assert s.status_code == 200, s.text
    assert safety_api.SERVICE.safety_context(uid)["support_mode"] is True
    r = client.post("/career/recommend", json=base, headers=H).json()
    ctx = r["cross_module_context_used"]
    assert ctx["recovery_mode"] is True
    assert "sos" not in str(ctx).lower() and "safety" not in str(ctx).lower()
    assert r["synergy"]["effective_weekly_hours"] < 12


def test_career_signals_reach_finance_and_all_modules_in_one_call(client, user):
    uid, H = user
    client.post("/finance/me/profile", json=PROFILE, headers=H)
    client.post("/career/recommend", json=dict(summary_text="I studied commerce and want to restart", weekly_hours=8), headers=H)
    f = client.get("/finance/me/coordinator", headers=H)
    assert f.status_code == 200, f.text
    assert f.json()["submodule"] == "Finance"
    allm = client.get("/integrated/me/all-modules", headers=H).json()
    assert allm["finance"]["submodule"] == "Finance" and allm["career"]["submodule"] == "Career"
    assert [x["submodule"] for x in allm["healthcare"]][:2] == ["Menstrual", "Fertility"]


def test_a_stopped_service_gives_a_clear_message(client, user):
    from gateway import services as svc
    uid, H = user
    saved = svc.URLS["career"]; svc.URLS["career"] = "http://127.0.0.1:1"
    try:
        r = client.get("/career/skills", headers=H)
        assert r.status_code == 503 and "not running" in r.json()["detail"]
    finally:
        svc.URLS["career"] = saved
