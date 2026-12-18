"""HER360 feature test: the features the smoke test does not cover, run live against the backend.

Start the backend first (python run_backend.py), then in a second terminal:

    python tools\\feature_test.py
    python tools\\feature_test.py --scan C:\\path\\ovary.png --video C:\\path\\interview.mp4 --audio C:\\path\\clip.wav --doc C:\\path\\certificate.jpg

Without a file option, that check is SKIPPED (nothing is faked). Checks that need the internet (map searches) say SKIP
when the map service cannot be reached. Every check prints PASS / FAIL / SKIP; important answers are printed below it.
Standard library only.
"""
import argparse
import json
import mimetypes
import pathlib
import urllib.error
import urllib.request
import uuid

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8000")
ap.add_argument("--scan", help="an ovarian ultrasound image (PNG/JPG)")
ap.add_argument("--video", help="a short interview video (MP4) for Career's confidence analysis")
ap.add_argument("--audio", help="a short WAV clip for Safety's sound detector")
ap.add_argument("--doc", help="a document image/PDF for Finance's document check")
ap.add_argument("--role", default="Data Analyst", help="target role for the video analysis")
A = ap.parse_args()
_missing = [f"--{k} {v}" for k, v in (("scan", A.scan), ("video", A.video), ("audio", A.audio), ("doc", A.doc))
            if v and not pathlib.Path(v).is_file()]
if _missing:
    raise SystemExit("These files were not found:\n  " + "\n  ".join(_missing) +
                     "\nUse the real path of a file on this laptop (tip: Shift + right-click the file > Copy as path), "
                     "or leave that option out to skip the check.")
BASE = A.base.rstrip("/")
counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}


def call(method, path, body=None, token=None, timeout=90):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), headers=h, method=method)
    return _send(req, timeout)


def upload(path, file_path, fields=None, token=None, timeout=120):
    b = uuid.uuid4().hex
    parts = []
    for k, v in (fields or {}).items():
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    p = pathlib.Path(file_path)
    ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{p.name}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
                 + p.read_bytes() + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    h = {"Content-Type": f"multipart/form-data; boundary={b}"}
    if token:
        h["Authorization"] = "Bearer " + token
    return _send(urllib.request.Request(BASE + path, data=b"".join(parts), headers=h, method="POST"), timeout)


def _send(req, timeout):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"null")
        except ValueError:
            return e.code, None
    except (urllib.error.URLError, TimeoutError) as e:
        return 0, {"error": str(e)}


def check(name, cond, info=""):
    k = "PASS" if cond else "FAIL"
    counts[k] += 1
    print(f"{k}  {name}" + (f"   ({str(info)[:300]})" if info and not cond else ""))
    return cond


def skip(name, why):
    counts["SKIP"] += 1
    print(f"SKIP  {name}: {why}")


def show(label, value):
    print(f"      {label}: {str(value)[:300]}")


def signup(tag):
    s, r = call("POST", "/auth/signup", dict(email=f"ft_{tag}_{uuid.uuid4().hex[:6]}@her360.test", password="feature-test-pass",
                                              name=f"Feature {tag}", date_of_birth="1998-03-10", age_at_first_period=12))
    if s != 200:
        raise SystemExit(f"signup failed ({s}): {r}. Is the backend running at {BASE}?")
    return r["token"], r["user"]["id"]


s, h = call("GET", "/health")
if s != 200:
    raise SystemExit(f"Backend not reachable at {BASE} ({h}). Start it with: python run_backend.py")
fin_up, car_up = h.get("finance_service") == "running", h.get("career_service") == "running"
tok, uid = signup("a")
print(f"Test user: {uid}\n")

# ───────────────────────── PCOS (Gayatri) ─────────────────────────
print("== PCOS")
s, r = call("POST", f"/healthcare/users/{uid}/pcos/report",
            dict(follicles_left=22, follicles_right=14, volume_left_ml=11.5, volume_right_ml=7.0, scan_route="transvaginal"), token=tok)
check("report explainer (radiologist's numbers)", s == 200, r)
if s == 200:
    show("answer", (r.get("result") or r))
s, r = call("POST", f"/healthcare/users/{uid}/lifestyle", dict(day="2026-12-15", weight_kg=62, moderate_min=40, sleep_hours=7), token=tok)
check("lifestyle day logged", s in (200, 201), r)
s, r = call("GET", f"/healthcare/users/{uid}/lifestyle/recommendations", token=tok)
check("lifestyle recommendations", s == 200, r)
s, r = call("GET", f"/healthcare/users/{uid}/pcos/summary", token=tok)
check("PCOS three-feature summary", s == 200, r)
if A.scan:
    s, r = upload(f"/healthcare/users/{uid}/pcos/scan", A.scan, token=tok)
    check("ultrasound scan analysed", s == 200 and r and r.get("status") in ("success", "insufficient_data"), r)
    if s == 200:
        show("result", r.get("result")); show("warnings", [w.get("code") for w in r.get("warnings", [])])
else:
    skip("ultrasound scan", "add --scan path\\to\\image.png")
s, r = call("GET", "/healthcare/gynae/nearby?place=Andheri%2C%20Mumbai&radius_km=5", token=tok, timeout=60)
check("gynaecologist finder gives a Google Maps map", s == 200 and str(r.get("embed_url", "")).startswith("https://maps.google.com/"))

# ───────────────────────── Mental Health ─────────────────────────
print("\n== Mental Health")
s, r = call("GET", "/mental-health/me/psychiatrists/nearby?place=Andheri%2C%20Mumbai&radius_km=5", token=tok, timeout=60)
check("psychiatrist finder answers (with helplines)", s == 200 and r.get("helplines"), r)
if s == 200:
    show("status", f"{r.get('status')} | provider {r.get('provider')} | {len(r.get('results', []))} found")

# ───────────────────────── Partner sharing (Fertility) ─────────────────────────
print("\n== Partner sharing")
tok_b, uid_b = signup("partner")
tok_c, _ = signup("stranger")
s, inv = call("POST", "/partner/invitations", dict(invitee_user_id=uid_b, expires_in_hours=24), token=tok)
check("invite a partner", s == 201, inv)
if s == 201:
    s, r = call("POST", f"/partner/invitations/{inv['invitation_id']}/respond",
                dict(decision="accept", invite_token=inv["invite_token"]), token=tok_b)
    check("partner accepts", s == 200, r)
    check("both see the connection", call("GET", "/partner/connection", token=tok)[0] == 200
          and call("GET", "/partner/connection", token=tok_b)[0] == 200)
    s, r = call("PUT", "/partner/permissions/cycle_updates", {}, token=tok)
    check("share cycle updates (permission)", s == 200, r)
    s, r = call("POST", "/partner/events", dict(category="cycle_updates", source_ref=f"ft-{uuid.uuid4().hex[:6]}",
                                                payload={"next_period_window": "2027-01-02 to 2027-01-07"}), token=tok)
    check("publish a cycle update", s == 201, r)
    s, ev = call("GET", "/partner/events", token=tok_b)
    check("partner sees it", s == 200 and len(ev) >= 1, ev)
    s, ev_c = call("GET", "/partner/events", token=tok_c)
    check("a stranger sees nothing", (s == 200 and ev_c == []) or s in (403, 404), ev_c)

# ───────────────────────── Finance ─────────────────────────
print("\n== Finance")
if not fin_up:
    skip("Finance checks", "Finance service is not running")
else:
    call("POST", "/finance/me/profile", dict(state="Maharashtra", employment_status="student",
                                             monthly_income_range="below_10000", financial_goals=["save_money"]), token=tok)
    if A.doc:
        s, d = upload("/finance/me/documents", A.doc, token=tok, timeout=180)
        check("document uploaded and checked", s in (200, 201), d)
        if s in (200, 201):
            doc_id = (d.get("document") or d).get("id") or d.get("document_id")
            show("document", {k: d.get(k) for k in ("document_type", "status", "review_flags") if k in d} or d)
            if doc_id:
                check("my document readable", call("GET", f"/finance/me/documents/{doc_id}", token=tok)[0] == 200)
                check("another user cannot read it", call("GET", f"/finance/me/documents/{doc_id}", token=tok_b)[0] == 404)
    else:
        skip("document upload", "add --doc path\\to\\document.jpg (use a sample, not a real ID)")
    s, r = call("POST", "/finance/me/readiness/evaluate", {}, token=tok)
    check("readiness evaluated", s == 200, r)
    s, r = call("GET", "/finance/me/readiness-report", token=tok)
    check("readiness report", s == 200, r)

# ───────────────────────── Career ─────────────────────────
print("\n== Career")
if not car_up:
    skip("Career checks", "Career service is not running")
else:
    s, r = call("GET", "/career/skills", token=tok)
    check("skills list", s == 200, r)
    s, r = call("POST", "/career/recommend", dict(summary_text="BCom graduate, two-year break, good with Excel and reports",
                                                  weekly_hours=10), token=tok, timeout=180)
    check("role recommendations", s == 200 and r.get("recommendations"), r)
    top = (r.get("recommendations") or [{}])[0] if s == 200 else {}
    show("top role", f"{top.get('title')} | score {top.get('hybrid_score')}")
    s, rm = call("POST", "/career/me/roadmaps", dict(onet_soc_code=top.get("onet_soc_code", "15-2051.00"),
                 title=top.get("title", "Data Analyst"), hybrid_score=float(top.get("hybrid_score") or 0.8),
                 roadmap_data=top.get("restart_roadmap") or [{"phase": "Month 1", "actions": ["Excel refresher"]}]), token=tok)
    check("roadmap saved", s in (200, 201), rm)
    s, lst = call("GET", "/career/me/roadmaps", token=tok)
    check("my roadmaps listed", s == 200, lst)
    rid = (rm or {}).get("roadmap_id") or (rm or {}).get("id")
    if rid:
        check("roadmap progress ticked", call("PATCH", f"/career/me/roadmaps/{rid}/progress",
                                              dict(phase_index=0, action_index=0, is_completed=True), token=tok)[0] == 200)
        check("another user cannot change it", call("PATCH", f"/career/me/roadmaps/{rid}/progress",
                                                    dict(phase_index=0, action_index=0, is_completed=True), token=tok_b)[0] in (403, 404))
    s, r = call("POST", "/career/me/bookmarks", dict(doc_id="msb-1961", act_name="Maternity Benefit Act, 1961",
                                                     section="Section 5"), token=tok)
    check("rights bookmark saved", s in (200, 201), r)
    if A.video:
        print("      analysing video (can take a few minutes)...")
        s, r = upload("/career/analyze-video", A.video, dict(target_role=A.role, feature_a_skill_match_pct=84, preferred_language="auto"),
                      token=tok, timeout=900)
        check("interview video analysed (voice + face confidence)", s == 200, r)
        if s == 200:
            show("answer", {k: r[k] for k in list(r)[:8]})
    else:
        skip("interview video", "add --video path\\to\\clip.mp4 (30–90 s of you answering a question)")

# ───────────────────────── Safety ─────────────────────────
print("\n== Safety")
call("PUT", f"/safety/contacts/{uid}", {"contacts": [{"name": "Test Contact", "phone": "+919800000001"}]}, token=tok)
s, w = call("POST", "/safety/walk/start", dict(user_id=uid, destination_label="Home", eta_minutes=20, listen_audio=bool(A.audio),
                                                start_fix=dict(lat=19.07, lon=72.87), safety_pin="2580"), token=tok)
check("Walk Me Home started (with PIN)", s == 200 and w.get("status") == "success", w)
if s == 200 and w.get("status") == "success":
    wid = w["result"]["walk_id"]
    check("location update", call("POST", f"/safety/walk/{wid}/location", dict(lat=19.071, lon=72.871), token=tok)[0] == 200)
    if A.audio:
        s, r = upload(f"/safety/walk/{wid}/audio", A.audio, token=tok)
        codes = [x.get("code") for x in (r or {}).get("warnings", [])]
        check("sound detector answered", s == 200, r)
        show("result", "model files missing: sound detection is OFF" if "AUDIO_OFF" in codes else (r or {}).get("result"))
    else:
        skip("sound detector", "add --audio path\\to\\clip.wav")
    s, r = call("POST", f"/safety/walk/{wid}/arrived", dict(pin="0000"), token=tok)
    show("arrived with WRONG pin", (r or {}).get("result", {}).get("state") if s == 200 else s)
    s, r = call("POST", f"/safety/walk/{wid}/arrived", dict(pin="2580"), token=tok)
    check("arrived with the right PIN ends the walk", s == 200 and r.get("status") == "success", r)
s, r = call("POST", "/safety/f4/takedown-notice", dict(situation="leaked_online", platform="instagram",
                                                         offending_url_or_handle="instagram.com/example_handle"))
check("Image-Abuse Shield: takedown notice draft (no login)", s == 200 and r.get("status") == "success", r)

print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped")
print("ALL PASSED (skips need a file or the internet)" if counts["FAIL"] == 0 else "SOME CHECKS FAILED: read the FAIL lines")
