"""HER360 demo pages, served by the gateway (one login for everything).

  /demo              hub: login or sign up, links to every module, "all modules in one call"
  /demo/healthcare   Menstrual + PCOS: the Healthcare team's own demo page (unchanged file) with the login added
  /demo/wellbeing    Fertility + Mental Health: cycle overview, reproductive state, support plan, psychiatrist finder
  /demo/finance      Finance: profile, scheme recommendations, document check, readiness report
  /demo/career       Career: role recommendations + roadmap, workplace rights assistant, interview video coach
  /demo/safety       -> /safety/demo (the Safety team's live demo page, login added in gateway/safety_bridge.py)

These pages are rough demo screens for the review, not the final app. They call the same gateway routes the app will
use, with the logged-in user's token, so every rule (login, ownership) applies to them too.
"""
import json
import pathlib

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from gateway import config

router = APIRouter(tags=["demo pages"], include_in_schema=False)
HC_DEMO = config.HEALTHCARE / "integration" / "demo"

CSS = """
*{box-sizing:border-box} body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:#fbf7f8;color:#1f2330}
main{max-width:1050px;margin:20px auto;padding:0 16px}
.card{background:#fff;border:1px solid #ecdde2;border-radius:10px;padding:16px 18px;margin-bottom:16px}
.card h2{margin:0 0 10px;font-size:18px;color:#7a1f3d}
label{display:block;font-size:13px;color:#555;margin:8px 0 3px}
input,select,textarea{width:100%;padding:8px;border:1px solid #dcc8cf;border-radius:6px;font:inherit}
textarea{min-height:70px}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
button{background:#7a1f3d;color:#fff;border:0;border-radius:6px;padding:8px 14px;margin-top:10px;cursor:pointer;font:inherit}
button.ghost{background:#fff;color:#7a1f3d;border:1px solid #7a1f3d}
button:disabled{opacity:.5;cursor:wait}
.out{margin-top:12px}
.pill{display:inline-block;padding:2px 9px;border-radius:12px;font-size:12px;background:#f6e7ec;color:#7a1f3d;margin:2px 4px 2px 0}
.pill.ok{background:#e3f4e8;color:#1e6b35} .pill.warn{background:#fff1dc;color:#8a4b00} .pill.bad{background:#fde5e5;color:#9b1c1c}
.item{border-top:1px solid #eee;padding:10px 0} .item:first-child{border-top:0}
.muted{color:#666;font-size:13px} .err{color:#9b1c1c}
details{margin-top:8px} pre{white-space:pre-wrap;font-size:12px;background:#f7f0f2;padding:8px;border-radius:6px;max-height:320px;overflow:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}
.tile{display:block;background:#fff;border:1px solid #ecdde2;border-radius:10px;padding:16px;text-decoration:none;color:inherit}
.tile:hover{border-color:#7a1f3d} .tile h3{margin:0 0 6px;color:#7a1f3d}
table{border-collapse:collapse;width:100%} td,th{border-bottom:1px solid #eee;text-align:left;padding:6px;font-size:14px}
h3{color:#7a1f3d;font-size:16px;margin:16px 0 6px}
.hero{background:linear-gradient(135deg,#7a1f3d,#a8395a);color:#fff;border-radius:14px;padding:26px 26px 22px;margin-bottom:18px}
.hero h1{margin:0 0 6px;font-size:26px} .hero p{margin:0;opacity:.92;max-width:720px;line-height:1.5}
.mods{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}
.mod{background:#fff;border:1px solid #ecdde2;border-radius:12px;padding:18px;display:flex;flex-direction:column}
.mod h3{margin:0 0 4px;font-size:19px} .mod .tag{color:#666;font-size:13px;margin-bottom:10px}
.mod ul{margin:0 0 14px;padding-left:18px;font-size:14px;line-height:1.55;flex:1}
.mod .go{display:block;text-align:center;background:#7a1f3d;color:#fff;border-radius:8px;padding:9px;text-decoration:none;margin-top:6px}
.mod .go.ghost{background:#fff;color:#7a1f3d;border:1px solid #7a1f3d}
.rec{border:1px solid #ecdde2;border-radius:10px;padding:14px 16px;margin:10px 0;background:#fff}
.rec .top{display:flex;justify-content:space-between;gap:10px;align-items:baseline;flex-wrap:wrap}
.rec .name{font-weight:600;font-size:16px} .rec ul{margin:6px 0 0;padding-left:18px;font-size:14px}
.bar{height:6px;background:#f1e3e8;border-radius:4px;overflow:hidden;margin:8px 0 4px;max-width:260px}
.bar i{display:block;height:100%;background:#7a1f3d}
.phase{margin:6px 0 0 0;font-size:14px} .phase b{color:#7a1f3d}
"""

# Login / sign-up box + helpers shared by the gateway's own demo pages.
COMMON_JS = r"""
let TOKEN = null, ME = null;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
async function api(path, opts = {}) {
  const o = Object.assign({}, opts);
  o.headers = Object.assign({}, o.headers || {}, TOKEN ? {Authorization: "Bearer " + TOKEN} : {});
  const r = await fetch(path, o);
  let j = null; try { j = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error((j && (j.detail || j.error)) ? (typeof (j.detail || j.error) === "string" ? (j.detail || j.error) : JSON.stringify(j.detail || j.error)) : ("HTTP " + r.status));
  return j;
}
const post = (p, b) => api(p, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(b || {})});
const put = (p, b) => api(p, {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(b || {})});
const raw = o => `<details><summary class="muted">Technical details (JSON from the API)</summary><pre>${esc(JSON.stringify(o, null, 2))}</pre></details>`;
const nice = v => { const t = String(v ?? "").replace(/_/g, " ").trim(); return t ? t[0].toUpperCase() + t.slice(1) : ""; };
const bar = f => `<div class="bar"><i style="width:${Math.max(0, Math.min(100, Math.round((+f || 0) * 100)))}%"></i></div>`;
function tidy(root) { (root || document).querySelectorAll(".pill").forEach(p => { if (/^[a-z0-9_]+$/.test(p.textContent)) p.textContent = nice(p.textContent); }); }
const pills = (a, cls = "") => (a || []).map(x => `<span class="pill ${cls}">${esc(x)}</span>`).join("");
async function run(btn, outId, fn) {
  btn.disabled = true; const t = btn.textContent; btn.textContent = "Working…";
  try { $(outId).innerHTML = await fn(); tidy($(outId)); } catch (e) { $(outId).innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  btn.disabled = false; btn.textContent = t;
}
function logout() { try { sessionStorage.removeItem("h360tok"); } catch (e) {} location.reload(); }
function loginBox() {
  const d = document.createElement("div");
  d.id = "h360login";
  d.style.cssText = "position:fixed;inset:0;background:rgba(20,10,40,.6);display:flex;align-items:center;justify-content:center;z-index:9999";
  d.innerHTML = `<div style="background:#fff;padding:20px 22px;border-radius:10px;width:330px;font-family:system-ui,Arial">
    <h3 style="margin:0 0 4px;color:#7a1f3d">HER360 demo</h3><p style="margin:0 0 10px;font-size:13px;color:#666">One account for every module.</p>
    <div><button type="button" id="lgTabIn" style="margin:0">Log in</button> <button type="button" class="ghost" id="lgTabUp" style="margin:0">Sign up</button></div>
    <input id="lgE" type="email" placeholder="email" style="margin-top:10px"><input id="lgP" type="password" placeholder="password (8+ characters)" style="margin-top:6px">
    <div id="lgUp" style="display:none"><input id="lgN" placeholder="name" style="margin-top:6px">
      <label>Date of birth</label><input id="lgD" type="date" value="2000-01-15">
      <label>Age at first period</label><input id="lgA" type="number" value="12" min="8" max="18"></div>
    <button type="button" id="lgGo" style="width:100%">Log in</button><div id="lgM" style="color:#9b1c1c;font-size:13px;margin-top:8px"></div></div>`;
  document.body.appendChild(d);
  let mode = "in";
  const setMode = m => { mode = m; $("lgUp").style.display = m === "up" ? "block" : "none"; $("lgGo").textContent = m === "up" ? "Create account" : "Log in";
    $("lgTabIn").className = m === "in" ? "" : "ghost"; $("lgTabUp").className = m === "up" ? "" : "ghost"; };
  $("lgTabIn").onclick = () => setMode("in"); $("lgTabUp").onclick = () => setMode("up");
  $("lgGo").onclick = async () => {
    const body = {email: $("lgE").value, password: $("lgP").value};
    if (mode === "up") Object.assign(body, {name: $("lgN").value || null, date_of_birth: $("lgD").value || null, age_at_first_period: +$("lgA").value || null});
    const r = await fetch(mode === "up" ? "/auth/signup" : "/auth/login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { $("lgM").textContent = typeof j.detail === "string" ? j.detail : "Please check the details (password needs 8+ characters)."; return; }
    loggedIn(j.user, j.token);
  };
}
function loggedIn(user, token) {
  TOKEN = token; ME = user; try { sessionStorage.setItem("h360tok", token); } catch (e) {}
  const b = $("h360login"); if (b) b.remove();
  const w = $("who"); if (w) w.innerHTML = `${esc(user.name || user.email)} <a href="#" onclick="logout()">(log out)</a>`;
  if (window.onReady) window.onReady(user);
}
async function startLogin() {
  let saved = null; try { saved = sessionStorage.getItem("h360tok"); } catch (e) {}
  if (saved) { const r = await fetch("/auth/me", {headers: {Authorization: "Bearer " + saved}}).catch(() => null);
    if (r && r.ok) return loggedIn(await r.json(), saved); }
  loginBox();
}
"""

NAV = """<style>
#h360bar{background:#7a1f3d;color:#fff;padding:0 20px;display:flex;gap:4px;align-items:center;flex-wrap:wrap;font:15px system-ui,Segoe UI,Arial,sans-serif;position:relative;z-index:50}
#h360bar>b{font-size:19px;margin-right:18px;padding:12px 0;letter-spacing:.3px} #h360bar a{color:#fff;text-decoration:none}
#h360bar .nv>a,#h360bar .dd>span{display:block;padding:13px 12px;cursor:pointer;opacity:.92} #h360bar .nv>a:hover,#h360bar .dd:hover>span{opacity:1;background:rgba(255,255,255,.12)}
#h360bar .dd{position:relative} #h360bar .dd>div{display:none;position:absolute;top:100%;left:0;background:#fff;border:1px solid #ecdde2;border-radius:0 0 8px 8px;min-width:220px;box-shadow:0 6px 18px rgba(0,0,0,.12)}
#h360bar .dd:hover>div{display:block} #h360bar .dd>div a{display:block;color:#7a1f3d;padding:10px 14px} #h360bar .dd>div a:hover{background:#f6e7ec}
#h360bar #who{margin-left:auto;font-size:14px;padding:12px 0} #h360bar #who a{text-decoration:underline}
</style><header id="h360bar"><b>HER360</b><span class="nv"><a href="/demo">Home</a></span>
<span class="dd"><span>Healthcare &#9662;</span><div><a href="/demo/healthcare">Menstrual health &amp; PCOS</a><a href="/demo/wellbeing">Fertility &amp; mental health</a></div></span>
<span class="nv"><a href="/demo/finance">Finance</a></span><span class="nv"><a href="/demo/career">Career</a></span>
<span class="dd"><span>Safety &#9662;</span><div><a href="/demo/safety">Walk With Me</a><a href="/demo/safety-help">Help, SOS &amp; reporting</a></div></span>
<span class="nv"><a href="/docs" target="_blank">API docs</a></span><span id="who"></span></header>"""


def page(title, body, script):
    return HTMLResponse(f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HER360 · {title}</title><style>{CSS}</style></head><body>{NAV}<main>{body}</main>
<script>{COMMON_JS}
{script}
startLogin();</script></body></html>""")


# ───────────────────────────── hub ─────────────────────────────
@router.get("/demo")
def hub():
    body = """<div class="hero"><h1>HER360</h1><p>One account for a woman's health, money, career and safety.
Each module works on its own and shares only what helps the others, with her consent.</p></div>
<div class="mods">
<div class="mod"><h3>Healthcare</h3><div class="tag">Cycles, PCOS, fertility and mental well-being</div>
<ul><li>Next-period range with how sure it is</li><li>PCOS screen, ultrasound check and report explainer</li><li>Fertile window and partner sharing</li><li>Support plan, daily check-in and mood trend</li><li>Gynaecologist and psychiatrist finder</li></ul>
<a class="go" href="/demo/healthcare">Menstrual health &amp; PCOS</a><a class="go ghost" href="/demo/wellbeing">Fertility &amp; mental health</a></div>
<div class="mod"><h3>Finance</h3><div class="tag">Government schemes and document readiness</div>
<ul><li>Schemes that match her profile, with reasons</li><li>What still needs checking before applying</li><li>Document check from an uploaded file</li><li>Step-by-step readiness plan with time and cost</li></ul>
<a class="go" href="/demo/finance">Open Finance</a></div>
<div class="mod"><h3>Career</h3><div class="tag">Returning to work after a break</div>
<ul><li>Roles that fit her skills, with a restart roadmap</li><li>Pace adjusted to stress and budget</li><li>Workplace rights answers with the law cited</li><li>Interview video coach</li></ul>
<a class="go" href="/demo/career">Open Career</a></div>
<div class="mod"><h3>Safety</h3><div class="tag">Help on the way home and after an incident</div>
<ul><li>Walk With Me: listens for screams and help words</li><li>Silent safeguards, safety PIN and duress PIN</li><li>One-tap SOS to trusted contacts</li><li>Image-abuse help and where to report</li></ul>
<a class="go" href="/demo/safety">Walk With Me</a><a class="go ghost" href="/demo/safety-help">Help, SOS &amp; reporting</a></div>
</div>
<div class="card" style="margin-top:18px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
<div><h2 style="margin:0">API docs</h2><div class="muted">Every route of the backend, with inputs and outputs. Use <b>Authorize</b> with your login token to try private routes.</div></div>
<a class="go" style="background:#7a1f3d;color:#fff;border-radius:8px;padding:9px 18px;text-decoration:none" href="/docs" target="_blank">Open API docs</a></div>"""
    return page("Home", body, "")


# ───────────────────────────── Menstrual + PCOS (team page, unchanged file) ─────────────────────────────
@router.get("/demo/healthcare")
def healthcare_page():
    html = (HC_DEMO / "index.html").read_text(encoding="utf-8")
    # One HER360 account = one Healthcare profile: hide the page's "new profile", profile picker and delete controls.
    nav = NAV + ("<style>#profile .grid>.card:first-child,#userSel,button[onclick='deleteUser()']{display:none!important}"
                 "#profile .grid{grid-template-columns:1fr!important}</style>")
    inject = f"""<script>(function () {{
{COMMON_JS}
  const plain = window.fetch.bind(window);
  window.fetch = (url, opts = {{}}) => {{ const o = Object.assign({{}}, opts);
    o.headers = Object.assign({{}}, o.headers || {{}}, TOKEN ? {{Authorization: "Bearer " + TOKEN}} : {{}}); return plain(url, o); }};
  window.logout = logout;
  window.onReady = u => {{ try {{ loadUsers(u.id); }} catch (e) {{}}
    document.querySelectorAll("#profile p.muted").forEach(p => {{ if (p.textContent.startsWith("Tip: use a separate profile"))
      p.textContent = "Tip: demo periods are added to what is already saved, so load one demo set per account."; }}); }};
  document.addEventListener("DOMContentLoaded", () => setTimeout(startLogin, 0));
}})();
</script>"""
    html = html.replace("<body>", "<body>" + nav, 1) if "<body>" in html else nav + html
    i = html.find("<script>")
    return HTMLResponse(html[:i] + inject + html[i:] if i >= 0 else html + inject)


@router.get("/demo/samples")
def samples():
    f = HC_DEMO / "samples" / "samples.json"
    return JSONResponse(json.loads(f.read_text()) if f.exists() else [])


# ───────────────────────────── Fertility + Mental Health ─────────────────────────────
@router.get("/demo/wellbeing")
def wellbeing_page():
    body = """<div class="card"><h2>Cycle overview (Menstrual → Fertility)</h2>
<p class="muted">Fertility reads the period log kept by the Menstrual module. Log periods on the Menstrual + PCOS page, or load 6 sample periods here.</p>
<button class="ghost" onclick="run(this,'ov',samplePeriods)">Load 6 sample periods</button> <button onclick="run(this,'ov',overview)">Show cycle overview</button>
<div class="out" id="ov"></div></div>
<div class="card"><h2>Ovulation signs (Fertility)</h2>
<p class="muted">For irregular cycles or PCOS a calendar guess is not reliable, so Fertility uses what she observes. Log a sign and the day it was seen.</p>
<div class="row"><div><label>Sign</label><select id="sg"><option value="lh_positive">Ovulation (LH) test positive</option><option value="temperature_rise">Morning temperature went up and stayed up (first day)</option><option value="mucus_peak">Last day of clear, stretchy mucus</option></select></div>
<div><label>Day</label><input id="sd" type="date"></div></div>
<button onclick="run(this,'so',addSign)">Save sign</button> <button class="ghost" onclick="run(this,'so',showSigns)">Show my signs</button><div class="out" id="so"></div></div>
<div class="card"><h2>Reproductive state</h2><p class="muted">One setting for every module. Pregnancy, postpartum, loss or paused pauses Menstrual, PCOS and Fertility (no reason is shown).</p>
<div class="row"><div><select id="rs"><option>cycle_tracking</option><option>active_pregnancy</option><option>postpartum</option><option>loss_confirmed</option><option>paused</option></select></div></div>
<button onclick="run(this,'rso',setState)">Save and show the overview</button><div class="out" id="rso"></div></div>
<div class="card"><h2>Partner sharing (Fertility)</h2>
<p class="muted">She decides what a partner sees, one category at a time. Only safe fields are shared; everything else is dropped by the backend.
For the demo, a partner account is created for you.</p>
<button class="ghost" onclick="run(this,'pc',partnerStatus)">Show my connection</button> <button onclick="run(this,'pc',makePartner)">Create a demo partner and connect</button>
<button class="ghost" onclick="run(this,'pc',disconnect)">Disconnect</button><div class="out" id="pc"></div>
<h3>What she shares</h3><div id="pperm" class="muted">Connect a partner first.</div>
<button onclick="run(this,'pe',shareCycle)">Share my cycle update</button> <button class="ghost" onclick="run(this,'pe',shareTask)">Ask partner: "Buy a heating pad"</button>
<button class="ghost" onclick="run(this,'pe',sendReminder)">Send partner a reminder</button>
<button class="ghost" onclick="run(this,'pe',partnerDashboard)">Open the partner's dashboard</button> <button class="ghost" onclick="run(this,'pe',transparency)">What exactly is shared?</button><div class="out" id="pe"></div></div>
<div class="card"><h2>Mental Health support plan</h2><label>How are you feeling?</label>
<textarea id="mt">I feel stressed and cannot sleep before my periods. Exams are next week.</textarea>
<div class="row"><div><label>Stress (0–10)</label><input id="ms" type="number" min="0" max="10" value="6"></div></div>
<button onclick="run(this,'mo',plan)">Get support plan</button><div class="out" id="mo"></div>
<h3>Did the plan help?</h3><div class="row"><div><select id="fb"><option value="completed">I did it</option><option value="partially_completed">I did part of it</option>
<option value="skipped">I skipped it</option><option value="rejected">Not for me</option></select></div>
<div><select id="fr"><option value="5">Very helpful (5)</option><option value="4" selected>Helpful (4)</option><option value="3">OK (3)</option><option value="2">Not much (2)</option><option value="1">Not at all (1)</option></select></div></div>
<button class="ghost" onclick="run(this,'fo',feedback)">Send feedback</button><div class="out" id="fo"></div></div>
<div class="card"><h2>Daily check-in and mood trend</h2><p class="muted">Private by default. A few check-ins over days give a trend.</p>
<label>One line about today</label><input id="ct" value="Tired and a bit anxious, slept badly.">
<div class="row"><div><label>Mood (0–10)</label><input id="cm" type="number" min="0" max="10" value="4"></div>
<div><label>Stress (0–10)</label><input id="cst" type="number" min="0" max="10" value="6"></div>
<div><label>Sleep (hours)</label><input id="csl" type="number" min="0" max="24" step="0.5" value="5"></div></div>
<button onclick="run(this,'cko',checkin)">Save check-in</button> <button class="ghost" onclick="run(this,'cko',trends)">Show my mood trend</button><div class="out" id="cko"></div></div>
<div class="card"><h2>Find a psychiatrist or therapist</h2><div class="row"><div><label>Area or city</label><input id="pp" value="Andheri, Mumbai"></div>
<div><label>Radius (km)</label><input id="pr" type="number" value="5" min="1" max="25"></div></div>
<button onclick="run(this,'po',psy)">Search</button><div class="out" id="po"></div></div>"""
    script = r"""
async function samplePeriods() {
  const T = new Date(), dates = [0, 28, 57, 85, 115, 143].map(d => new Date(T - (10 + d) * 864e5).toISOString().slice(0, 10));
  await post(`/healthcare/users/${ME.id}/periods`, {dates}); return await overview();
}
async function overview() {
  const r = await api("/integrated/me/cycle-overview"), m = r.menstrual || {}, f = r.fertility || {}, c = r.cycle_context || {};
  const mr = m.result || {}, fr = f.result || {};
  let h = `<table><tr><td>Menstrual</td><td><span class="pill">${esc(m.status)}</span> ${mr.next_start_low ? `Next period <b>${esc(mr.next_start_low)} – ${esc(mr.next_start_high)}</b> · cycles ${esc(mr.cycle_regularity)}` : esc((m.warnings || []).map(w => w.message).join(" "))}</td></tr>`;
  h += `<tr><td>Fertility</td><td><span class="pill">${esc(f.status)}</span> ${fr.range_start_date ? `Estimated ovulation window <b>${esc(fr.range_start_date)} – ${esc(fr.range_end_date)}</b> <span class="muted">(${fr.cycle_type_used === "observed_signs" ? "from the signs she logged" : "from past cycle lengths"}, ${esc(fr.confidence_label)} confidence)</span>${(f.warnings || []).map(w => `<br><span class="muted">${esc(w.message)}</span>`).join("")}` : esc((f.warnings || []).map(w => w.message).join(" "))}</td></tr>`;
  h += `<tr><td>For other modules</td><td>Cycle day <b>${esc(c.cycle_day ?? "-")}</b> · phase <b>${esc(c.cycle_phase ?? "-")}</b></td></tr></table>`;
  return h + raw(r);
}
const SIGNS = {lh_positive: "LH test positive", temperature_rise: "Temperature rise", mucus_peak: "Mucus peak"};
async function showSigns() {
  const r = await api("/integrated/me/fertility-signs");
  return (r.signs.map(s => `<div class="item">${esc(s.day)} · ${esc(SIGNS[s.sign])} <button class="ghost" onclick="run(this,'so',() => removeSign('${esc(s.day)}','${esc(s.sign)}'))">Remove</button></div>`).join("") || `<p class="muted">No signs logged yet.</p>`) + await overview();
}
async function addSign() {
  if (!$("sd").value) throw new Error("Choose the day first.");
  await post("/integrated/me/fertility-signs", {day: $("sd").value, sign: $("sg").value}); return await showSigns();
}
async function removeSign(day, sign) { await api(`/integrated/me/fertility-signs?day=${day}&sign=${sign}`, {method: "DELETE"}); return await showSigns(); }
async function setState() { await put("/integrated/me/reproductive-state", {reproductive_state: $("rs").value}); return await overview(); }
async function plan() {
  const r = await post("/mental-health/support-plan", {user_text: $("mt").value, stress_intensity_0_10: +$("ms").value});
  const s = r.support_response || {}, a = r.severity_assessment || {}, n = r.nlp_signals || {};
  let h = `<p>Feeling: <span class="pill">${esc(n.primary_emotion)}</span> Concern: <span class="pill">${esc(n.primary_concern)}</span>
    Priority: <span class="pill ${a.requires_immediate_escalation ? "bad" : "warn"}">${esc(a.support_priority)}</span></p>`;
  if ((a.helplines || []).length) h += `<p class="err">Please reach out now: ${a.helplines.map(x => esc(x.name + " " + (x.contact || x.number || ""))).join(" · ")}</p>`;
  h += (s.wellness_plan || []).map(p => `<div class="item"><b>${esc(p.step)}. ${esc(p.title)}</b> <span class="muted">${esc(p.type)} · ${esc(p.duration_minutes)} min</span><br><span style="white-space:pre-line">${esc(p.instructions)}</span></div>`).join("");
  return h + `<p class="muted">${esc(n.disclaimer)}</p>` + raw(r);
}
// ---- partner sharing ----
let P = null;
const CATS = {cycle_updates: "Cycle day and phase", fertile_window_ovulation: "Fertile window", pregnancy_updates: "Pregnancy milestones",
  reminders: "Reminders", shared_tasks_activities: "Shared tasks", pregnancy_loss_information: "Loss support", ppd_information: "Postpartum check-ins"};
async function asPartner(method, path, body) {
  if (!P) throw new Error("Create a demo partner first.");
  const r = await fetch(path, {method, headers: {"Content-Type": "application/json", Authorization: "Bearer " + P.token}, body: body ? JSON.stringify(body) : undefined});
  const j = await r.json().catch(() => null); if (!r.ok) throw new Error((j && j.detail) || ("HTTP " + r.status)); return j;
}
async function partnerStatus() {
  let c; try { c = await api("/partner/connection"); } catch (e) { $("pperm").innerHTML = "Connect a partner first."; return `<p class="muted">No partner connected yet.</p>`; }
  await perms(); return `<p>Connected · <span class="pill">${esc(c.status)}</span> <span class="muted">partner ${esc(c.partner_user_id)}</span></p>`;
}
async function makePartner() {
  const email = `partner_${Date.now()}@her360.demo`, password = "partner-demo-1";
  const r = await fetch("/auth/signup", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({email, password, name: "Demo partner"})});
  const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || "Partner sign-up failed");
  P = {token: j.token, user: j.user};
  const inv = await post("/partner/invitations", {invitee_user_id: P.user.id, expires_in_hours: 24});
  const acc = await asPartner("POST", `/partner/invitations/${inv.invitation_id}/respond`, {decision: "accept", invite_token: inv.invite_token});
  await perms();
  return `<p>Invited <b>${esc(email)}</b> (password ${password}); the partner accepted. <span class="pill">${esc(acc.status)}</span></p><p class="muted">Nothing is shared until she turns a category on below.</p>`;
}
async function disconnect() { await api("/partner/connection", {method: "DELETE"}); P = null; $("pperm").innerHTML = "Connect a partner first."; return `<p>Disconnected. The partner sees nothing now.</p>`; }
async function perms() {
  const r = await api("/partner/permissions");
  $("pperm").innerHTML = (r.permissions || []).map(p => `<label style="display:inline-block;margin:4px 14px 4px 0;color:#1f2330;font-size:14px"><input type="checkbox" style="width:auto" ${p.state === "granted" ? "checked" : ""}
    onchange="togglePerm('${p.category}', this)"> ${esc(CATS[p.category] || p.category)}</label>`).join("");
}
async function togglePerm(cat, box) {
  try { box.checked ? await put(`/partner/permissions/${cat}`, {}) : await api(`/partner/permissions/${cat}`, {method: "DELETE"}); }
  catch (e) { box.checked = !box.checked; alert(e.message); }
}
async function partnerSees() {
  const ev = await asPartner("GET", "/partner/events");
  return `<h3>What the partner sees</h3>` + (ev.map(e => `<div class="item"><span class="pill">${esc(CATS[e.category] || e.category)}</span> ${esc(JSON.stringify(e.safe_payload))}</div>`).join("") || `<p class="muted">Nothing yet.</p>`);
}
async function shareCycle() {
  const c = (await api("/integrated/me/cycle-overview")).cycle_context || {};
  const sent = {cycle_day: c.cycle_day, cycle_phase: c.cycle_phase, symptoms: "cramps, low mood", private_note: "diary entry"};
  try { await post("/partner/events", {category: "cycle_updates", source_ref: "demo-" + Date.now(), payload: sent}); }
  catch (e) { throw new Error(e.message.includes("permission") ? "Turn on 'Cycle day and phase' first." : e.message); }
  return `<p class="muted">She sent: ${esc(JSON.stringify(sent))}</p>` + await partnerSees();
}
async function shareTask() {
  let t; try { t = await post("/partner/tasks", {title: "Buy a heating pad"}); }
  catch (e) { throw new Error(e.message.includes("permission") ? "Turn on 'Shared tasks' first." : e.message); }
  const a = await asPartner("PATCH", `/partner/tasks/${t.id}/acknowledge`);
  return `<p>Task “${esc(t.title)}” sent; the partner tapped OK: <span class="pill ok">${esc(a.status)}</span></p>`;
}
async function partnerDashboard() {
  const d = await asPartner("GET", "/partner/dashboard");
  return `<h3>Partner's dashboard</h3>` + (d.shared_events.map(e => `<div class="item"><span class="pill">${esc(CATS[e.category] || e.category)}</span> ${esc(JSON.stringify(e.safe_payload))}</div>`).join("")
    + d.shared_tasks.map(t => `<div class="item"><span class="pill">Task</span> ${esc(t.title)} · ${esc(t.status)}</div>`).join("") || `<p class="muted">Nothing is shared right now.</p>`) + `<p class="muted">${esc(d.notice)}</p>`;
}
async function transparency() {
  let r; try { r = await api("/partner/transparency"); } catch (e) { throw new Error("Connect a partner first."); }
  const say = l => l.map(x => esc(x.replaceAll("_", " "))).join(", ");
  return `<h3>What exactly is shared</h3>` + r.categories.map(c => `<div class="item"><b>${esc(CATS[c.category] || c.category)}</b> <span class="pill ${c.state === "granted" ? "ok" : ""}">${c.state === "granted" ? "on" : c.state === "expired" ? "expired" : "off"}</span><br>
    <span class="muted">${c.state === "granted" ? "Partner can see" : "If turned on, partner would see"}: ${say(c.included_fields)}. Never shown: ${say(c.excluded_fields)}.</span></div>`).join("");
}
async function sendReminder() {
  if (!P) throw new Error("Create a demo partner first.");
  let n; try { n = await post("/partner/notifications", {recipient_user_id: P.user.id, category: "reminders", message_id: "period_soon_" + Date.now()}); }
  catch (e) { throw new Error(e.message.includes("permission") ? "Turn on 'Reminders' first." : e.message); }
  const d = await post(`/partner/notifications/${n.id}/deliver`, {});
  return `<p>Reminder queued, then <span class="pill ${d.status === "delivered" ? "ok" : "warn"}">${esc(d.status)}</span>${d.status === "delivered" ? "" : " because 'Reminders' is off"}. If she records a loss, pregnancy updates to the partner stop.</p>`;
}
// ---- check-in, trend, feedback ----
async function checkin() {
  const r = await post("/mental-health/checkins", {user_text: $("ct").value, mood_rating_0_10: +$("cm").value, stress_intensity_0_10: +$("cst").value, sleep_duration_hours: +$("csl").value});
  return `<p>Saved for ${esc(r.checkin_date)} · priority <span class="pill warn">${esc(r.support_priority)}</span> · private: ${r.private_by_default ? "yes" : "no"}</p>` + raw(r);
}
async function trends() {
  const r = await api(`/mental-health/trends/${ME.id}`), m = r.mood_trend || {}, f = r.feedback_adjustment || {};
  return `<p>Mood trend: <span class="pill">${esc(m.trend)}</span> <span class="muted">from ${esc(m.total_checkins_including_persisted ?? m.checkin_count)} check-ins</span></p>
    <p>Next step from feedback: <span class="pill">${esc(f.next_action)}</span></p>` + raw(r);
}
async function feedback() {
  const r = await post("/mental-health/feedback", {completion_status: $("fb").value, helpfulness_rating_1_5: +$("fr").value});
  return `<p>Next: <span class="pill">${esc(r.next_action)}</span></p><p class="muted">${esc(r.note || "")}</p>` + raw(r);
}
async function psy() {
  const r = await api(`/mental-health/me/psychiatrists/nearby?place=${encodeURIComponent($("pp").value)}&radius_km=${+$("pr").value}`);
  let h = `<p><span class="pill">${esc(r.status)}</span> ${esc(r.message || "")}</p>`;
  h += (r.results || []).map(x => `<div class="item"><b>${esc(x.name)}</b> <span class="muted">${esc(x.distance_km ?? "")} km</span><br>${esc(x.address || "")} ${esc(x.phone || "")}</div>`).join("");
  if (r.map_embed_url) h += `<iframe src="${esc(r.map_embed_url)}" title="Psychiatrists on Google Maps" style="width:100%;height:380px;border:1px solid #ecdde2;border-radius:10px;margin-top:8px" loading="lazy" allowfullscreen></iframe>`;
  h += `<p><a href="${esc(r.backup_search_link)}" target="_blank">Open in Google Maps</a></p>`;
  h += `<p class="muted">Helplines: ${(r.helplines || []).map(x => esc(x.name + ": " + x.contact)).join(" · ")}</p>`;
  return h + raw(r);
}"""
    script += r"""
window.onReady = () => partnerStatus().then(h => { $("pc").innerHTML = h; }).catch(() => {});"""
    return page("Fertility + Mental Health", body, script)


# ───────────────────────────── Finance ─────────────────────────────
@router.get("/demo/finance")
def finance_page():
    body = """<div class="card"><h2>Your finance profile</h2><p class="muted">Age comes from your HER360 account (Finance covers ages 16–40).</p>
<div class="row"><div><label>State</label><input id="fs" value="Maharashtra"></div>
<div><label>Work</label><select id="fe"><option value="student">Student</option><option value="employed">Employed</option><option value="self_employed">Self-employed</option><option value="unemployed">Not working</option><option value="homemaker">Homemaker</option></select></div>
<div><label>Monthly income</label><select id="fi"><option value="below_10000">Below ₹10,000</option><option value="10000_to_25000">₹10,000 – 25,000</option><option value="25000_to_50000">₹25,000 – 50,000</option><option value="above_50000">Above ₹50,000</option></select></div></div>
<label>Goals</label><div class="row"><label><input type="checkbox" class="fg" value="save_money" checked style="width:auto"> Save money</label>
<label><input type="checkbox" class="fg" value="borrow_or_fund" checked style="width:auto"> Borrow / fund</label>
<label><input type="checkbox" class="fg" value="financial_support" style="width:auto"> Financial support</label>
<label><input type="checkbox" class="fg" value="learn_investing" style="width:auto"> Learn investing</label></div>
<button onclick="run(this,'po',saveProfile)">Save profile</button><div class="out" id="po"></div></div>
<div class="card"><h2>Schemes for you</h2><p class="muted">Matched against official eligibility rules. A match is a starting point, not an approval.</p><button onclick="run(this,'ro',recs)">Show recommendations</button><div class="out" id="ro"></div></div>
<div class="card"><h2>All schemes and portals</h2><p class="muted">The full list Finance checks against, before matching to you.</p>
<button class="ghost" onclick="run(this,'ao',allOpps)">Show all</button><div class="out" id="ao"></div></div>
<div class="card"><h2>Document check</h2><p class="muted">Upload a sample document (PDF, PNG, JPG). Use a SAMPLE, not a real ID.</p>
<input type="file" id="fd" accept=".pdf,.png,.jpg,.jpeg,.webp"><button onclick="run(this,'do',upload)">Upload and check</button><div class="out" id="do"></div></div>
<div class="card"><h2>Readiness report</h2><p class="muted">Which documents and steps are still needed for the matched schemes.</p>
<button onclick="run(this,'re',readiness)">Evaluate readiness</button><div class="out" id="re"></div></div>"""
    script = r"""
window.onReady = async () => { try { const p = await api("/finance/me/profile"); $("po").innerHTML = `<p class="muted">Saved profile found (id ${esc(p.id || p.profile_id || "")}).</p>`; } catch (e) {} };
async function saveProfile() {
  const goals = [...document.querySelectorAll(".fg:checked")].map(x => x.value);
  const r = await post("/finance/me/profile", {state: $("fs").value, employment_status: $("fe").value, monthly_income_range: $("fi").value, financial_goals: goals});
  return `<p><span class="pill ok">Saved</span> ${esc(r.message || "Your profile is saved. Open “Schemes for you” next.")}</p>` + raw(r);
}
const OPS = {gte: "at least", lte: "at most", eq: "is", in: "one of", gt: "above", lt: "below"};
const rule = x => `${esc(nice(x.attribute))} ${x.actual != null ? `<b>${esc(x.actual)}</b>` : ""} ${x.operator && typeof x.expected !== "object" ? `<span class="muted">(needs ${esc(OPS[x.operator] || x.operator)} ${esc(x.expected)})</span>` : ""}`;
function recCard(x, kind) {
  const ok = (x.passed_rules || []), check = (x.unknown_rules || []).concat(x.failed_rules || []);
  const label = kind === "eligible" ? '<span class="pill ok">Likely eligible</span>' : kind === "verify" ? '<span class="pill warn">Check a few details</span>' : '<span class="pill">Information portal</span>';
  return `<div class="rec"><div class="top"><span class="name">${esc(x.name)}</span>${label}</div>
    <div class="muted">${esc(x.provider || "")} · ${esc(nice(x.category))}</div>
    ${x.relevance_score != null ? bar(x.relevance_score) + `<div class="muted">Relevance ${Math.round(x.relevance_score * 100)}%</div>` : ""}
    ${(x.relevance_reasons || []).length ? `<ul>${x.relevance_reasons.map(r => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
    ${ok.length ? `<div style="margin-top:6px;font-size:14px"><b>Matches:</b> ${ok.map(r => "✓ " + rule(r)).join(" · ")}</div>` : ""}
    ${check.length ? `<div style="margin-top:4px;font-size:14px"><b>Still to check:</b><ul>${check.map(r => `<li>${esc(r.source_note || nice(r.attribute))}</li>`).join("")}</ul></div>` : ""}</div>`;
}
function opp(x) { return `<div class="item"><b>${esc(x.name)}</b> <span class="pill">${esc(x.category)}</span> <span class="muted">${esc(x.provider || "")}</span>
  ${x.relevance_score != null ? `<span class="muted"> · relevance ${(+x.relevance_score).toFixed(2)}</span>` : ""}<br>${(x.relevance_reasons || x.reasons || []).map(esc).join(" ")}</div>`; }
async function recs() {
  const r = await api("/finance/me/recommendations"), el = r.eligible || [], nv = r.needs_verification || [], inf = r.information_resources || [];
  let h = `<p>${el.length} likely eligible · ${nv.length} to check · ${inf.length} useful portals · <span class="muted">${esc(r.excluded_ineligible_count ?? 0)} ruled out</span></p>`;
  if (el.length) h += `<h3>Likely eligible</h3>` + el.map(x => recCard(x, "eligible")).join("");
  if (nv.length) h += `<h3>Might fit: check these details</h3>` + nv.map(x => recCard(x, "verify")).join("");
  if (!el.length && !nv.length) h += `<p class="muted">No scheme matches the current profile yet. Try other goals or income.</p>`;
  if (inf.length) h += `<h3>Useful portals</h3>` + inf.map(x => recCard(x, "info")).join("");
  return h + raw(r);
}
async function allOpps() { const r = await api("/finance/opportunities"), list = Array.isArray(r) ? r : (r.opportunities || []);
  return `<p class="muted">${list.length} schemes and portals</p>` + list.map(x => `<div class="item"><b>${esc(x.name)}</b> <span class="pill">${esc(x.category)}</span> <span class="muted">${esc(x.provider || "")}${x.availability_status ? " · " + esc(nice(x.availability_status)) : ""}</span><br>${esc(x.description || "")}</div>`).join("") + raw(r); }
async function upload() {
  const f = $("fd").files[0]; if (!f) throw new Error("Choose a file first.");
  const fd = new FormData(); fd.append("file", f);
  const r = await api("/finance/me/documents", {method: "POST", body: fd}), d = r.document || r;
  return `<p>Detected document: <span class="pill">${esc(d.document_type || d.detected_type || "unknown")}</span></p>` +
    ((d.review_flags || r.review_flags || []).map(x => `<div class="item"><span class="pill warn">${esc(x.flag_type)}</span> ${esc(x.message)}</div>`).join("") || `<p class="muted">No review flags.</p>`) + raw(r);
}
async function readiness() {
  await post("/finance/me/readiness/evaluate", {});
  const r = await api("/finance/me/readiness-report"), rep = r.report || r, tasks = ((rep.preparation_plan || {}).tasks) || [];
  const days = tasks.reduce((n, t) => n + (+t.estimated_days || 0), 0), cost = tasks.reduce((n, t) => n + (+t.estimated_cost || 0), 0);
  return `<p>Overall: <span class="pill ${r.overall_readiness_status === "ready" ? "ok" : "warn"}">${esc(r.overall_readiness_status)}</span>
    ${tasks.length ? `<span class="muted"> · ${tasks.length} steps · about ${days} days · about ₹${Math.round(cost)} in total</span>` : ""}</p>` +
    tasks.map((t, i) => `<div class="rec"><div class="top"><span class="name">${i + 1}. ${esc(nice(t.action_key))}</span><span class="pill">${esc(t.action_type)}</span></div>
      <div class="muted">About ${esc(t.estimated_days)} days · ₹${esc(Math.round(+t.estimated_cost || 0))}</div><div style="font-size:14px;margin-top:4px">${esc(t.reason)}</div></div>`).join("") +
    `<p class="muted">${esc(rep.disclaimer || "")}</p>` + raw(r);
}"""
    return page("Finance", body, script)


# ───────────────────────────── Career ─────────────────────────────
@router.get("/demo/career")
def career_page():
    body = """<div class="card"><h2>Roles for you and a restart roadmap</h2>
<p class="muted">Your stress level, recovery mode and learning budget from the other modules are taken into account automatically.</p>
<label>Your skills (pick any)</label><div id="sk" class="muted">Loading skills…</div>
<div class="row"><div><label>Software you know</label><input id="ctools" value="Excel, Tally"></div>
<div><label>Work mode</label><select id="cwm"><option>Flexible / Remote</option><option>Remote / Hybrid</option><option>On-site</option></select></div></div>
<label>About you</label><textarea id="cs">I have a BCom degree, worked 3 years in accounts, then took a 2-year break. Good with Excel and reports.</textarea>
<div class="row"><div><label>Hours per week</label><input id="ch" type="number" value="10" min="1" max="60"></div></div>
<button onclick="run(this,'co',recommend)">Recommend roles</button> <button class="ghost" onclick="run(this,'cpo',saveCareerProfile)">Save as my career profile</button>
<div class="out" id="cpo"></div><div class="out" id="co"></div></div>
<div class="card"><h2>My saved roadmaps</h2><button class="ghost" onclick="run(this,'mo',mine)">Show saved roadmaps</button><div class="out" id="mo"></div></div>
<div class="card"><h2>Workplace rights assistant (India)</h2><input id="rq" value="How many weeks of maternity leave am I entitled to?">
<button onclick="run(this,'ro',rights)">Ask</button> <button class="ghost" onclick="run(this,'bo',bookmarks)">My bookmarks</button><div class="out" id="ro"></div><div class="out" id="bo"></div></div>
<div class="card"><h2>Interview video coach</h2><p class="muted">A 30–90 s .mp4 or .webm of you answering a question. Analysis can take a few minutes.</p>
<div class="row"><div><label>Target role</label><input id="vr" value="Data Analyst"></div><div><label>Video</label><input type="file" id="vf" accept=".mp4,.webm,video/*"></div></div>
<button onclick="run(this,'vo',video)">Analyse my video</button><div class="out" id="vo"></div></div>"""
    script = r"""
let RECS = [], CITES = [];
const chosenSkills = () => [...document.querySelectorAll(".skc:checked")].map(x => x.value);
const tools = () => $("ctools").value.split(",").map(x => x.trim()).filter(Boolean);
window.onReady = async () => {
  let saved = null; try { saved = await api("/career/me/profile"); } catch (e) {}
  try { const s = await api("/career/skills"), have = new Set((saved && saved.core_skills) || ["Mathematics", "Writing"]);
    $("sk").innerHTML = (s.core_skills || []).map(k => `<label style="display:inline-block;margin:2px 12px 2px 0;color:#1f2330;font-size:13px"><input type="checkbox" class="skc" value="${esc(k)}" style="width:auto" ${have.has(k) ? "checked" : ""}> ${esc(k)}</label>`).join(""); }
  catch (e) { $("sk").textContent = "Skills list not available (" + e.message + ")"; }
  if (saved) { $("cs").value = saved.summary_text || $("cs").value; $("ch").value = saved.weekly_hours || $("ch").value;
    if ((saved.software_tools || []).length) $("ctools").value = saved.software_tools.join(", ");
    $("cpo").innerHTML = `<p class="muted">Loaded your saved career profile.</p>`; }
};
async function saveCareerProfile() {
  const r = await post("/career/me/profile", {summary_text: $("cs").value, core_skills: chosenSkills(), software_tools: tools(), work_mode: $("cwm").value, weekly_hours: +$("ch").value});
  return `<p><span class="pill ok">saved</span> Career profile stored.</p>` + raw(r);
}
async function recommend() {
  const r = await post("/career/recommend", {summary_text: $("cs").value, weekly_hours: +$("ch").value, core_skills: chosenSkills(), software_tools: tools(), work_mode: $("cwm").value}); RECS = r.recommendations || [];
  const s = r.synergy || {}, ctx = r.cross_module_context_used || {};
  const ctxBits = [ctx.stress_level ? "stress " + nice(ctx.stress_level).toLowerCase() : "", ctx.recovery_mode ? "recovery mode on" : "",
    ctx.monthly_upskilling_budget_inr != null ? "learning budget ₹" + ctx.monthly_upskilling_budget_inr + "/month" : ""].filter(Boolean);
  let h = (ctxBits.length || s.wellness_adaptation_note) ? `<p class="muted">Adjusted for: ${esc(ctxBits.join(" · ") || "no signals yet")}${s.wellness_adaptation_note ? "<br>" + esc(s.wellness_adaptation_note) : ""}</p>` : "";
 h += RECS.map((x, i) => { const rm = x.restart_roadmap || {}, ic = x.india_context || {}, links = x.apply_links || [];
    return `<div class="rec"><div class="top"><span class="name">${i + 1}. ${esc(x.title)}</span><span class="pill ok">${(+x.hybrid_score * 100).toFixed(0)}% match</span></div>
      ${bar(x.hybrid_score)}${ic.estimated_reentry_ctc_inr ? `<div class="muted">Typical re-entry pay: ${esc(ic.estimated_reentry_ctc_inr)}</div>` : ""}
      ${(ic.indian_job_titles || []).length ? `<div class="muted">Common India titles: ${esc(ic.indian_job_titles.join(", "))}</div>` : ""}
      ${(x.matched_core_skills || []).length ? `<div style="margin-top:6px;font-size:14px"><b>Skills you have:</b> ${pills(x.matched_core_skills, "ok")}</div>` : ""}
      ${(x.priority_skill_gaps || []).length ? `<div style="font-size:14px"><b>Skills to build:</b> ${pills(x.priority_skill_gaps, "warn")}</div>` : ""}
      ${(x.top_hot_tech_to_learn || []).length ? `<div style="font-size:14px"><b>Tools to learn:</b> ${pills(x.top_hot_tech_to_learn)}</div>` : ""}
      ${rm.Why_Recommended ? `<p style="font-size:14px;margin:8px 0 4px"><b>Why this role:</b> ${esc(rm.Why_Recommended)}</p>` : ""}
      ${(rm.Phases || []).length ? `<details><summary style="color:#7a1f3d;cursor:pointer">Restart roadmap (${rm.Phases.length} phases)</summary>${rm.Phases.map(p => `<div class="phase"><b>${esc(p.Phase)}</b><ul>${(p.Actions || []).map(a => `<li>${esc(a)}</li>`).join("")}</ul></div>`).join("")}</details>` : ""}
      ${links.length ? `<div style="margin:10px 0 8px;font-size:14px"><b>Where to apply:</b><div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">${links.map(l => `<a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" style="display:inline-block;padding:4px 10px;border-radius:999px;font-size:12px;text-decoration:none;border:1px solid #7a1f3d;background:${l.type === "returnship" ? "#fdf2f5" : "#fff"};color:#7a1f3d">${esc(l.label)} ↗</a>`).join("")}</div></div>` : ""}
      <button class="ghost" onclick="save(${i}, this)">Save this roadmap</button></div>`; }).join("");
  return h + raw(r);
}
async function save(i, b) { const x = RECS[i];
  await post("/career/me/roadmaps", {onet_soc_code: x.onet_soc_code, title: x.title, hybrid_score: x.hybrid_score, roadmap_data: x.restart_roadmap || []});
  b.textContent = "Saved ✓"; b.disabled = true; }
async function mine() { const r = await api("/career/me/roadmaps"), list = Array.isArray(r) ? r : (r.roadmaps || r.items || []);
  return (list.map(x => { const id = x.roadmap_id || x.id, done = new Set((x.progress || []).filter(p => p.is_completed).map(p => p.phase_index + ":" + p.action_index));
    const phases = (x.roadmap_data && (x.roadmap_data.Phases || x.roadmap_data)) || [];
    const steps = Array.isArray(phases) ? phases.map((p, pi) => `<div><b>${esc(p.Phase || p.phase || "Phase " + (pi + 1))}</b>${(p.Actions || p.actions || []).map((a, ai) =>
      `<label style="display:block;color:#1f2330;font-size:14px;margin:2px 0 2px 12px"><input type="checkbox" style="width:auto" ${done.has(pi + ":" + ai) ? "checked" : ""} onchange="tick(${id},${pi},${ai},this)"> ${esc(a)}</label>`).join("")}</div>`).join("") : "";
    const total = Array.isArray(phases) ? phases.reduce((n, p) => n + (p.Actions || p.actions || []).length, 0) : 0;
    return `<div class="item"><b>${esc(x.title)}</b> <span class="pill ok">${done.size}/${total} steps done</span> <button class="ghost" style="margin:0 0 0 8px;padding:3px 10px" onclick="delRoadmap(${id}, this)">Delete</button>${steps}</div>`; }).join("")
    || `<p class="muted">Nothing saved yet.</p>`) + raw(r); }
async function tick(id, pi, ai, box) { try { await api(`/career/me/roadmaps/${id}/progress`, {method: "PATCH", headers: {"Content-Type": "application/json"},
  body: JSON.stringify({phase_index: pi, action_index: ai, is_completed: box.checked})}); } catch (e) { box.checked = !box.checked; alert(e.message); } }
async function delRoadmap(id, b) { await api(`/career/me/roadmaps/${id}`, {method: "DELETE"}); b.closest(".item").remove(); }
async function bookmark(i, b) { const c = CITES[i];
  await post("/career/me/bookmarks", {doc_id: c.doc_id || c.act_name, act_name: c.act_name || c.doc_id, section: c.section || "", source_url: c.source_url || null});
  b.textContent = "Bookmarked ✓"; b.disabled = true;
  try { $("bo").innerHTML = await bookmarks(); } catch (e) {} }
async function bookmarks() { const r = await api("/career/me/bookmarks"), list = r.bookmarks || (Array.isArray(r) ? r : []);
  return `<h3>My bookmarks</h3>` + (list.map(x => `<div class="item">${esc(x.act_name)} · ${esc(x.section)} ${x.source_url ? `<a href="${esc(x.source_url)}" target="_blank" rel="noopener noreferrer">source</a>` : ""}</div>`).join("") || `<p class="muted">No bookmarks yet.</p>`) + raw(r); }
async function rights() {
  const r = await post("/career/rights-assistant", {query: $("rq").value});
  CITES = r.citations || [];
  const pts = r.key_points || [];
  const summaryHtml = pts.length
    ? `<ul style="margin:8px 0 10px 18px;font-size:14px;line-height:1.5">${pts.map(p => `<li style="margin-bottom:4px">${esc(p)}</li>`).join("")}</ul>`
    : `<p style="white-space:pre-line">${esc(r.answer)}</p>`;
  const fullLawHtml = r.full_legal_text
    ? `<details style="margin:6px 0 12px"><summary style="color:#7a1f3d;cursor:pointer;font-size:14px">View full legal section</summary><div style="white-space:pre-line;font-size:13px;line-height:1.5;margin-top:8px;padding:10px 12px;background:#faf7f8;border:1px solid #eadce0;border-radius:8px">${esc(r.full_legal_text)}</div></details>`
    : "";
  return `<p><span class="pill ${r.status === "ANSWERED" ? "ok" : "warn"}">${esc(nice(String(r.status || "").toLowerCase()))}</span>${r.confidence_score != null ? ` <span class="muted">confidence ${esc(Math.round((+r.confidence_score <= 1 ? r.confidence_score * 100 : r.confidence_score)))}%</span>` : ""}</p>` +
    summaryHtml + fullLawHtml +
    (CITES.length ? "<h3>Sources in the law</h3>" : "") +
    CITES.map((c, i) => `<div class="item">${esc(c.act_name || c.doc_id)} · ${esc(c.section || "")} ${c.source_url ? `<a href="${esc(c.source_url)}" target="_blank" rel="noopener noreferrer">source</a>` : ""}
      <button class="ghost" style="margin:0 0 0 8px;padding:3px 10px" onclick="bookmark(${i}, this)">Bookmark</button></div>`).join("") +
    `<p class="muted">${esc(r.disclaimer || "")}</p>` + raw(r);
}
async function video() {
  const f = $("vf").files[0]; if (!f) throw new Error("Choose a video first.");
  const fd = new FormData(); fd.append("file", f); fd.append("target_role", $("vr").value); fd.append("feature_a_skill_match_pct", "84"); fd.append("preferred_language", "auto");
  const r = await api("/career/analyze-video", {method: "POST", body: fd});
  return `<div class="rec"><div class="top"><span class="name">On camera: ${esc(r.on_camera_delivery_score_pct)}%</span><span class="muted">On paper: ${esc(r.on_paper_skill_score_pct)}% · gap ${esc(r.paper_vs_camera_gap_pct)}%</span></div>
    ${bar((+r.on_camera_delivery_score_pct || 0) / 100)}</div>` + ((r.deterministic_coaching_tips || []).length ? "<h3>Coaching tips</h3><ul>" + r.deterministic_coaching_tips.map(t => `<li>${esc(t)}</li>`).join("") + "</ul>" : "") + raw(r);
}"""
    return page("Career", body, script)


# ───────────────────────────── Safety help and SOS (F4 by Bhoomika, F5, contacts, SOS) ─────────────────────────────
@router.get("/demo/safety-help")
def safety_help_page():
    body = """<div class="card"><h2>Helplines (India)</h2><div class="out" id="hl"></div></div>
<div class="card"><h2>Trusted contacts</h2><p class="muted">Saved to your account and used by SOS and Walk With Me. Emergency numbers (112 etc.) can't be saved as contacts.</p>
<div class="row"><div><label>Name</label><input id="c1n" value="Riya"></div><div><label>Phone</label><input id="c1p" value="+91 98765 43210"></div></div>
<div class="row"><div><label>Name (optional)</label><input id="c2n"></div><div><label>Phone</label><input id="c2p"></div></div>
<button onclick="run(this,'co',saveContacts)">Save contacts</button><div class="out" id="co"></div></div>
<div class="card"><h2>SOS</h2><p class="muted">Demo mode: messages go to the on-screen outbox only. Nobody is actually contacted.</p>
<button style="background:#9b1c1c" onclick="run(this,'so',sos)">SOS now</button><div class="out" id="so"></div></div>
<div class="card"><h2>What to do and where to report</h2><div class="row"><div><label>What happened?</label><select id="sit"></select></div>
<div style="flex:0 0 120px"><label>Your age</label><input id="sage" type="number" value="22" min="10" max="100"></div></div>
<button onclick="run(this,'go',guide)">Show the steps</button><div class="out" id="go"></div></div>
<div class="card"><h2>Image-abuse help (F4)</h2><p class="muted">For leaked, morphed or threatened intimate images. No image is ever uploaded.</p>
<div class="row"><div><label>Situation</label><select id="fs"><option value="leaked_online">Leaked online</option><option value="morphed_deepfake">Morphed / deepfake</option>
<option value="blackmail_threat">Someone is threatening to share</option></select></div>
<div><label>Platform</label><select id="fp"><option value="instagram">Instagram</option><option value="facebook">Facebook</option><option value="whatsapp">WhatsApp</option>
<option value="x">X</option><option value="youtube">YouTube</option><option value="telegram">Telegram</option><option value="google_search">Google Search</option><option value="other">Other</option></select></div>
<div style="flex:0 0 120px"><label>Age</label><input id="fa" type="number" value="22" min="10" max="100"></div></div>
<label><input type="checkbox" id="fo" checked style="width:auto"> I still have the original image (needed for StopNCII)</label>
<button onclick="run(this,'to',triage)">1. What should I do now?</button><div class="out" id="to"></div>
<h3>2. Draft a takedown notice</h3>
<div class="row"><div><label>Link or account that posted it</label><input id="fu" value="instagram.com/fake_account_123"></div>
<div><label>Date it happened</label><input id="fd" type="date"></div><div><label>Sign as</label><input id="fl" value="Affected Individual"></div></div>
<button onclick="run(this,'no',notice)">Draft the notice</button><div class="out" id="no"></div></div>
<div class="card"><h2>What Safety tells other modules</h2><button class="ghost" onclick="run(this,'xo',context)">Show my safety context</button><div class="out" id="xo"></div></div>"""
    script = r"""
const helpl = a => (a || []).map(x => `<span class="pill">${esc(x.number)}</span> ${esc(x.name)}`).join("<br>");
const steps = a => (a || []).map(x => `<div class="item">${esc(x.text)} ${x.source_url ? `<a href="${esc(x.source_url)}" target="_blank">link</a>` : ""}</div>`).join("");
window.onReady = async () => {
  try { const h = await api("/safety/helplines"); $("hl").innerHTML = helpl(h.result.helplines) + `<p class="muted">${esc((h.warnings || []).map(w => w.message).join(" "))}</p>`; } catch (e) {}
  try { const s = await api("/safety/help/report"); $("sit").innerHTML = s.result.situations.map(x => `<option value="${esc(x.key)}">${esc(x.title)}</option>`).join(""); } catch (e) {}
  try { const c = (await api(`/safety/contacts/${ME.id}`)).result.contacts || [];
    [["c1n", "c1p"], ["c2n", "c2p"]].forEach(([n, p], i) => { if (c[i]) { $(n).value = c[i].name; $(p).value = c[i].phone || ""; } });
    if (c.length) $("co").innerHTML = `<p class="muted">${c.length} saved contact(s) loaded.</p>`; } catch (e) {}
};
async function saveContacts() {
  const contacts = [["c1n", "c1p"], ["c2n", "c2p"]].map(([n, p]) => ({name: $(n).value.trim(), phone: $(p).value.trim() || null})).filter(c => c.name);
  const r = await put(`/safety/contacts/${ME.id}`, {contacts});
  return `<p><span class="pill ${r.status === "success" ? "ok" : "bad"}">${esc(r.status)}</span> ${esc(r.result && r.result.count != null ? r.result.count + " saved" : "")} ${esc((r.warnings || []).map(w => w.message).join(" "))}</p>` + raw(r);
}
const where = () => new Promise(ok => { if (!navigator.geolocation) return ok(null);
  navigator.geolocation.getCurrentPosition(p => ok({lat: p.coords.latitude, lon: p.coords.longitude, accuracy_m: p.coords.accuracy}), () => ok(null), {timeout: 6000}); });
async function sos() {
  const fix = await where();
  const r = await post("/safety/sos", {user_id: ME.id, display_name: ME.name || "Your contact", fix}), x = r.result || {};
  const ob = await api("/safety/demo/outbox").catch(() => null);
  return `<p><span class="pill bad">${esc(x.state)}</span> ${esc(x.screen_message)} · contacts notified: <b>${esc(x.contacts_notified)}</b> · location ${fix ? "shared" : "not available"}</p>` +
    (x.suggested_actions || []).map(a => a.type === "open_dialer" ? `<p><a href="tel:${esc(a.number)}">Call ${esc(a.number)}</a> <span class="muted">${esc(a.note)}</span></p>` : "").join("") +
    `<h3>Outbox (what contacts would get)</h3>` + ((ob && ob.result.messages || []).slice(-3).map(m => `<div class="item">${esc(m).replace(/https?:\/\/[^\s<]+/g, u => `<a href="${u}" target="_blank">${u.includes("maps.google") ? "Open location in Google Maps" : u}</a>`)}</div>`).join("") || `<p class="muted">Outbox is on only when HER360_DEMO=1.</p>`) + raw(r);
}
async function guide() {
  const r = await api(`/safety/help/report?situation=${encodeURIComponent($("sit").value)}&age=${+$("sage").value}`), g = r.result || {};
  return `<h3>${esc(g.title)}</h3>` + steps(g.steps) + (g.helplines ? `<p>${helpl(g.helplines)}</p>` : "") +
    (g.needs_expert_review ? `<p class="muted">Draft guidance; to be reviewed by a legal expert.</p>` : "") + raw(r);
}
const f4body = () => ({situation: $("fs").value, platform: $("fp").value, age: +$("fa").value || null});
async function triage() {
  const r = await post("/safety/f4/triage", Object.assign(f4body(), {has_original_copy: $("fo").checked})), x = r.result || {}, pl = x.platform || {}, st = x.stopncii_guide || {};
  return `<h3>Do this first</h3>` + steps(x.immediate_priority_steps) +
    `<h3>Report on ${esc(pl.name)}</h3><p>${esc(pl.how_to_report)} <a href="${esc(pl.report_url)}" target="_blank">Open the report page</a></p><p class="muted">${esc(pl.grievance_note)}</p>` +
    `<h3>StopNCII</h3><p><span class="pill ${st.eligible ? "ok" : "warn"}">${st.eligible ? "eligible" : "not eligible"}</span> ${esc(st.reason)} ${st.url ? `<a href="${esc(st.url)}" target="_blank">stopncii.org</a>` : ""}</p>` +
    (st.steps || []).map(t => `<div class="item">${esc(t)}</div>`).join("") +
    `<h3>Legal timelines</h3>` + (x.india_takedown_timelines || []).map(t => `<div class="item"><b>${esc(t.window)}</b> · ${esc(t.rule)} <span class="muted">${esc(t.applies_to)}</span></div>`).join("") +
    `<h3>Keep this evidence</h3>` + (x.evidence_checklist || []).map(t => `<div class="item"><b>${esc(t.item)}</b>: ${esc(t.detail)}</div>`).join("") +
    `<h3>Next steps</h3>` + steps(x.guided_steps) + `<p>${helpl(x.helplines)}</p>` + raw(r);
}
async function notice() {
  const b = Object.assign(f4body(), {offending_url_or_handle: $("fu").value, incident_date: $("fd").value || null, complainant_label: $("fl").value || "Affected Individual"});
  const r = await post("/safety/f4/takedown-notice", b), x = r.result || {}, po = x.official_portals || {};
  return `<p><b>Subject:</b> ${esc(x.notice_subject)}</p><textarea id="nb" style="height:260px">${esc(x.notice_body)}</textarea>
    <button class="ghost" onclick="navigator.clipboard.writeText($('nb').value); this.textContent='Copied ✓'">Copy notice</button>` +
    `<h3>Laws cited (draft)</h3>` + (x.cited_provisions_draft || []).map(t => `<div class="item">${esc(t)}</div>`).join("") +
    `<h3>For the cyber-crime complaint (NCRP)</h3>` + (x.ncrp_filing_checklist || []).map(t => `<div class="item"><b>${esc(t.item)}</b>: ${esc(t.detail)}</div>`).join("") +
    `<p>${Object.entries(po).map(([k, v]) => `<a href="${esc(v)}" target="_blank">${esc(k.replace(/_/g, " "))}</a>`).join(" · ")}</p><p class="muted">${esc(x.disclaimer)}</p>` + raw(r);
}
async function context() { const r = await api(`/safety/context/${ME.id}`), x = r.result || {};
  return `<p>Commute risk <span class="pill">${esc(x.commute_risk)}</span> · recent safety event <span class="pill">${esc(x.recent_safety_event)}</span> · support mode <span class="pill">${esc(x.support_mode)}</span></p>` + raw(r); }
"""
    return page("Safety help and SOS", body, script)


@router.get("/demo/safety")
def safety_page():
    return RedirectResponse("/safety/demo")


def mount_samples(app):
    """Sample ultrasound images used by the Menstrual + PCOS page (PCOSGen held-out test images, CC BY 4.0)."""
    from fastapi.staticfiles import StaticFiles
    if (HC_DEMO / "samples").exists():
        app.mount("/demo/sample-files", StaticFiles(directory=HC_DEMO / "samples"), name="demo-samples")
