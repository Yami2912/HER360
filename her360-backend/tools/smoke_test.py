"""Check the RUNNING backend end to end, the way the app will use it.

1. start the backend in one terminal:   python run_backend.py
2. in a second terminal:                python tools/smoke_test.py
It signs up a new test user, logs periods, and checks every connection between the modules. PASS/FAIL per step.
Uses only the Python standard library. Base URL: first argument, default http://127.0.0.1:8000
"""
import json
import sys
import uuid
import urllib.error
import urllib.request
from datetime import date, timedelta

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
ok_all = True


def call(method, path, body=None, token=None, headers=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def check(name, cond, info=""):
    global ok_all
    ok_all &= bool(cond)
    print(("PASS  " if cond else "FAIL  ") + name + (f"   ({info})" if info and not cond else ""))


s, h = call("GET", "/health")
check("backend is running", s == 200, h)
check("ultrasound model loaded", s == 200 and h.get("ultrasound_model_loaded"), "scan check will answer MODEL_NOT_AVAILABLE")

email = f"smoke_{uuid.uuid4().hex[:8]}@her360.test"
s, r = call("POST", "/auth/signup", dict(email=email, password="smoke-test-password", name="Smoke Test",
                                         date_of_birth="2000-06-15", age_at_first_period=12))
check("signup", s == 200, r)
tok, uid = r["token"], r["user"]["id"]
check("login", call("POST", "/auth/login", dict(email=email, password="smoke-test-password"))[0] == 200)
check("no login -> refused", call("GET", "/integrated/me/cycle-overview")[0] == 401)
s, p = call("GET", f"/healthcare/users/{uid}", token=tok)
check("one signup created the Healthcare profile", s == 200 and p["user"]["id"] == uid, p)

T = date.today()
dates = [T - timedelta(days=10 + d) for d in (0, 28, 57, 85, 115, 143)]
s, _ = call("POST", f"/healthcare/users/{uid}/periods", dict(dates=[d.isoformat() for d in dates]), token=tok)
check("log 6 periods (Menstrual)", s == 200)

s, o = call("GET", "/integrated/me/cycle-overview", token=tok)
check("Menstrual -> next period range", s == 200 and o["menstrual"]["status"] == "success", o)
check("Menstrual -> Fertility ovulation estimate", o["fertility"]["status"] == "success", o["fertility"])
check("cycle day and phase for other modules", o["cycle_context"].get("cycle_day") == 11, o["cycle_context"])
print("      next period:", o["menstrual"]["result"]["next_start_low"], "to", o["menstrual"]["result"]["next_start_high"],
      "| ovulation:", o["fertility"]["result"]["range_start_date"], "to", o["fertility"]["result"]["range_end_date"],
      "| phase:", o["cycle_context"]["cycle_phase"])

s, sc = call("POST", f"/healthcare/users/{uid}/pcos/screen",
             dict(weight_gain=True, excess_hair_growth=False, skin_darkening=False, pimples=True), token=tok)
check("PCOS screen uses the logged cycles", s == 200 and sc["screen"]["status"] == "success", sc)

s, mh = call("POST", "/mental-health/support-plan", dict(user_text="I feel stressed and cannot sleep before my periods",
             stress_intensity_0_10=6), token=tok, headers={"X-User-Id": "USR_001"})
check("Mental Health support plan", s == 200, mh)
s, cp = call("GET", "/integrated/me/coordinator-payload", token=tok)
subs = [x["submodule"] for x in cp.get("results", [])]
check("Coordinator gets all four Healthcare results", subs == ["Menstrual", "Fertility", "PCOS", "Mental Health"], subs)
check("Mental Health record saved under THIS user (not USR_001)", "Mental Health" in subs)

s, _ = call("PUT", "/integrated/me/reproductive-state", dict(reproductive_state="postpartum"), token=tok)
s, o = call("GET", "/integrated/me/cycle-overview", token=tok)
check("paused state pauses Menstrual and Fertility together",
      o["menstrual"]["status"] == "paused" and o["fertility"]["status"] == "paused", [o["menstrual"]["status"], o["fertility"]["status"]])
check("paused output gives no reason", "postpartum" not in json.dumps(o).lower())
call("PUT", "/integrated/me/reproductive-state", dict(reproductive_state="cycle_tracking"), token=tok)

# ---------------- Finance (its own server, through the gateway) ----------------
s, h = call("GET", "/health")
if h.get("finance_service") != "running":
    print("SKIP  Finance steps: Finance service is not running (see finance_service.log)")
else:
    s, fp = call("POST", "/finance/me/profile", dict(state="Maharashtra", employment_status="student",
                 monthly_income_range="below_10000", financial_goals=["save_money", "borrow_or_fund"]), token=tok)
    check("Finance profile (age filled in from the account)", s in (200, 201), fp)
    s, fr = call("GET", "/finance/me/recommendations", token=tok)
    check("Finance scheme recommendations", s == 200, fr)
    s, fc = call("GET", "/finance/me/coordinator", token=tok)
    check("Finance Coordinator result", s == 200 and fc.get("submodule") == "Finance", fc)
    other = call("POST", "/auth/signup", dict(email=f"other_{uuid.uuid4().hex[:8]}@her360.test", password="smoke-test-password",
                 date_of_birth="2001-01-01"))[1]["token"]
    check("another user has no access to my Finance profile", call("GET", "/finance/me/recommendations", token=other)[0] == 404)

# ---------------- Career (its own server, through the gateway) ----------------
if h.get("career_service") != "running":
    print("SKIP  Career steps: Career service is not running (see career_service.log; first start downloads models)")
else:
    s, cr = call("POST", "/career/recommend", dict(summary_text="I studied commerce and want to restart my career after a break",
                 weekly_hours=10), token=tok)
    check("Career recommendations", s == 200 and cr.get("recommendations"), cr)
    check("Healthcare + Finance context reached Career", "cross_module_context_used" in cr, cr)
    print("      context used:", cr.get("cross_module_context_used"), "| top role:",
          (cr.get("recommendations") or [{}])[0].get("title"))
    s, _ = call("POST", "/career/me/profile", dict(summary_text="Commerce graduate, 3 years break", core_skills=["Writing"],
                software_tools=["Excel"], weekly_hours=10), token=tok)
    check("Career profile saved under my account", s == 200 and call("GET", "/career/me/profile", token=tok)[0] == 200)
    s, ra = call("POST", "/career/rights-assistant", dict(query="How many weeks of maternity leave am I entitled to?"), token=tok)
    check("Workplace rights assistant", s == 200, ra)

# ---- Safety (inside the gateway) ----
s, hl = call("GET", "/safety/helplines")
check("Safety helplines open without login", s == 200, hl)
s, _ = call("PUT", f"/safety/contacts/{uid}", {"contacts": [{"name": "Smoke Contact", "phone": "+919800000001"}]}, token=tok)
s2, cs = call("GET", f"/safety/contacts/{uid}", token=tok)
check("Safety trusted contact saved", s == 200 and s2 == 200 and cs["result"]["count"] == 1, cs)
s, wk = call("POST", "/safety/walk/start", dict(user_id=uid, destination_label="Home", eta_minutes=20, listen_audio=False,
                                                start_fix=dict(lat=19.07, lon=72.87)), token=tok)
check("Walk Me Home started", s == 200 and wk.get("status") == "success", wk)
if s == 200 and wk.get("status") == "success":
    wid = wk["result"]["walk_id"]
    s, done = call("POST", f"/safety/walk/{wid}/arrived", {}, token=tok)
    check("Walk ended (arrived)", s == 200 and done.get("status") == "success", done)
s, _ = call("GET", "/safety/contacts/USR_001", token=tok)
check("another user's Safety contacts refused", s == 403)

s, allm = call("GET", "/integrated/me/all-modules", token=tok)
check("every module's result in one call", s == 200 and "healthcare" in allm and "safety" in allm, allm)

print("\nALL PASSED" if ok_all else "\nSOME CHECKS FAILED: read the FAIL lines above")
print(f"(test user left in the database: {email})")
sys.exit(0 if ok_all else 1)
