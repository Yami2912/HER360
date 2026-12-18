"""Safety module (feature/safety) inside the gateway. The module's files are unchanged; this file only connects them.

The Safety router (/safety/...) runs inside the gateway, like Healthcare. What this file adds:

1. Trusted contacts in PostgreSQL. The module keeps them in a dict (CONTACTS) "for the demo"; here that dict is
   replaced by one that reads and writes the table her360_safety_contacts, so contacts survive a restart.
   Walks stay in the module's memory: an active walk is lost if the backend restarts (see CHANGES.md).
2. Identity (enforced in gateway/main.py): login required except for the help pages, helplines and health check;
   /safety/contacts/{id} and /safety/context/{id} only for your own id; user_id in the body of /safety/walk/start and
   /safety/sos must be yours; /safety/walk/{walk_id}/... only for your own walks (others get "walk not found").
3. Safety's Coordinator result in /integrated/me/all-modules (its own adapter, coarse fields only).
4. The live demo page (/safety/demo) served with a login box on top: it logs in, adds the token to every call and
   fills in the real user id. The demo outbox (every alert "sent", for all users) only works with HER360_DEMO=1.
"""
import json
import os
import re
import pathlib
from collections.abc import MutableMapping
from datetime import datetime, timezone

from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from starlette.requests import Request
from sqlalchemy import JSON, Column, DateTime, String, Table, delete, insert, select, update

from gateway.accounts import engine, metadata
from safety.backend import safety_api                                   # Safety's router, service and contacts
from safety.backend.schemas import Contact
from safety.integration import safety_coordinator_adapter as safety_adapter

router = safety_api.router

contacts_table = Table("her360_safety_contacts", metadata,
                       Column("user_id", String(40), primary_key=True),
                       Column("contacts", JSON, nullable=False),
                       Column("updated_at", DateTime(timezone=True), nullable=False))


class DbContacts(MutableMapping):
    """Drop-in for Safety's CONTACTS dict: user_id -> list of Contact, stored in PostgreSQL."""

    def __getitem__(self, uid):
        with engine.connect() as c:
            row = c.execute(select(contacts_table.c.contacts).where(contacts_table.c.user_id == uid)).first()
        if row is None:
            raise KeyError(uid)
        return [Contact(**x) for x in row[0]]

    def __setitem__(self, uid, contacts):
        data = [x.model_dump() if hasattr(x, "model_dump") else dict(x) for x in contacts]
        now = datetime.now(timezone.utc)
        with engine.begin() as c:
            if c.execute(select(contacts_table.c.user_id).where(contacts_table.c.user_id == uid)).first():
                c.execute(update(contacts_table).where(contacts_table.c.user_id == uid).values(contacts=data, updated_at=now))
            else:
                c.execute(insert(contacts_table).values(user_id=uid, contacts=data, updated_at=now))

    def __delitem__(self, uid):
        with engine.begin() as c:
            c.execute(delete(contacts_table).where(contacts_table.c.user_id == uid))

    def __iter__(self):
        with engine.connect() as c:
            return iter([r[0] for r in c.execute(select(contacts_table.c.user_id))])

    def __len__(self):
        return len(list(iter(self)))

    def clear(self):
        """safety_api.reset() (tests/demo only) calls CONTACTS.clear(); real users' contacts are never wiped from here."""


safety_api.CONTACTS = DbContacts()


def walk_owner(walk_id):
    """User id of a walk, or None if there is no such walk (safety_api.SERVICE is read each time: reset() replaces it)."""
    w = safety_api.SERVICE.walks.get(walk_id)
    return w.user_id if w else None


def not_found_body(walk_id):
    return safety_api._not_found(walk_id)


def safety_coordinator(uid):
    return safety_adapter.to_coordinator_format(safety_api.context(uid))


# ---------- live demo page and outbox ----------
DEMO_MODE = os.environ.get("HER360_DEMO", "0") == "1"
_DEMO_HTML = pathlib.Path(safety_api.__file__).parent / "demo_web" / "index.html"
_LOGIN_BOX = """
<div id="h360login" style="position:fixed;inset:0;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;z-index:9999">
 <form id="h360f" style="background:#fff;padding:20px 22px;border-radius:8px;min-width:280px;font-family:sans-serif">
  <h3 style="margin:0 0 10px">HER360 login</h3>
  <input id="h360e" type="email" placeholder="email" required style="width:100%;box-sizing:border-box;margin:4px 0;padding:7px">
  <input id="h360p" type="password" placeholder="password" required style="width:100%;box-sizing:border-box;margin:4px 0;padding:7px">
  <button style="margin-top:8px;padding:7px 16px">Log in</button>
  <div id="h360m" style="color:#b00020;font-size:13px;margin-top:8px"></div>
 </form>
</div>
<script>
(function () {
  let token = null;
  const plain = window.fetch.bind(window);
  window.fetch = (url, opts = {}) => {
    const o = Object.assign({}, opts);
    o.headers = Object.assign({}, o.headers || {}, token ? { Authorization: "Bearer " + token } : {});
    return plain(url, o);
  };
  function ready(user, t) {
    token = t;
    try { sessionStorage.setItem("h360tok", t); } catch (e) {}
    document.getElementById("h360login").remove();
    const u = document.getElementById("uid");
    if (u) { u.value = user.id; u.readOnly = true; }
    const n = document.getElementById("uname");
    if (n && user.name) n.value = user.name;
  }
  let saved = null;
  try { saved = sessionStorage.getItem("h360tok"); } catch (e) {}
  if (saved) plain("/auth/me", { headers: { Authorization: "Bearer " + saved } })
      .then(r => r.ok ? r.json() : null).then(u => { if (u) ready(u, saved); }).catch(() => {});
  document.getElementById("h360f").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const r = await plain("/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: document.getElementById("h360e").value, password: document.getElementById("h360p").value }) });
    const j = await r.json().catch(() => ({}));
    if (r.ok) ready(j.user, j.token); else document.getElementById("h360m").textContent = j.detail || "Login failed";
  });
})();
</script>
"""

demo_router = APIRouter(tags=["safety"])
_BAR = ('<div style="background:#7a1f3d;color:#fff;padding:10px 20px;font:14px system-ui,Arial">'
        '<a href="/demo" style="color:#fff;font-weight:700;text-decoration:none;margin-right:14px">HER360</a>'
        '<a href="/demo" style="color:#fff;margin-right:14px">&larr; all modules</a>'
        '<a href="/demo/safety-help" style="color:#fff">Safety help and SOS</a></div>')


@demo_router.get("/safety/demo", response_class=HTMLResponse)
def demo_page():
    """Safety's live demo page (unchanged file) with a HER360 login box added in front of its script."""
    html = _DEMO_HTML.read_text(encoding="utf-8")
    theme = "<style>:root{--accent:#7a1f3d;--bg:#fbf7f8;--line:#ecdde2}</style>"   # one HER360 wine theme
    html = html.replace("</head>", theme + "</head>", 1)
    from gateway.demo_pages import NAV                                       # same HER360 menu as the other demo pages
    bar = NAV.replace('<span id="who"></span>', '')
    html = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + bar, html, count=1)
    i = html.find("<script>")
    return html[:i] + _LOGIN_BOX + html[i:] if i >= 0 else html + _LOGIN_BOX


async def form_user_id(request):
    """user_id field of a multipart form, read without using up the body for the route."""
    body = await request.body()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}
    try:
        return (await Request(request.scope, receive).form()).get("user_id")
    except Exception:
        return None
