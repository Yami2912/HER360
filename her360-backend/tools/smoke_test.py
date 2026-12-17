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

print("\nALL PASSED" if ok_all else "\nSOME CHECKS FAILED: read the FAIL lines above")
print(f"(test user left in the database: {email})")
sys.exit(0 if ok_all else 1)
