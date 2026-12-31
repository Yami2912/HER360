"""Safety inside the gateway: one login, contacts in the database, nobody can see or control another user's walk."""
from datetime import datetime, timezone

C = {"contacts": [{"name": "Sister", "phone": "+919800000001"}]}


def _walk(client, uid, H, **extra):
    body = dict(user_id=uid, destination_label="Home", eta_minutes=20, listen_audio=False,
                start_fix=dict(lat=19.07, lon=72.87), **extra)
    return client.post("/safety/walk/start", json=body, headers=H)


def test_help_pages_work_without_login(client):
    for path in ("/safety/health", "/safety/helplines", "/safety/help/image-abuse?age=17", "/safety/help/report"):
        assert client.get(path).status_code == 200, path
    r = client.post("/safety/f4/triage", json=dict(age=20, situation="leaked_online", platform="instagram"))
    assert r.status_code == 200 and r.json()["status"] == "success"


def test_everything_else_needs_login(client, user):
    uid, _ = user
    assert client.get(f"/safety/contacts/{uid}").status_code == 401
    assert client.post("/safety/sos", json=dict(user_id=uid)).status_code == 401


def test_contacts_are_saved_in_the_database_and_only_yours(client, user):
    uid, H = user
    r = client.put(f"/safety/contacts/{uid}", json=C, headers=H)
    assert r.status_code == 200 and r.json()["result"]["count"] == 1
    from gateway.safety_bridge import DbContacts
    assert DbContacts()[uid][0].name == "Sister"            # read back from the table, not memory
    assert client.get(f"/safety/contacts/{uid}", headers=H).json()["result"]["count"] == 1
    assert client.get("/safety/contacts/USR_001", headers=H).status_code == 403
    assert client.put("/safety/contacts/someone_else", json=C, headers=H).status_code == 403


def test_emergency_numbers_cannot_be_contacts(client, user):
    uid, H = user
    r = client.put(f"/safety/contacts/{uid}", json={"contacts": [{"name": "Police", "phone": "112"}]}, headers=H)
    assert r.json()["status"] == "error"


def test_walk_with_saved_contacts_and_ownership(client, user):
    uid, H = user
    client.put(f"/safety/contacts/{uid}", json=C, headers=H)
    r = _walk(client, uid, H)
    assert r.status_code == 200 and r.json()["status"] == "success", r.text
    walk_id = r.json()["result"]["walk_id"]
    assert client.get(f"/safety/walk/{walk_id}", headers=H).json()["status"] == "success"

    other = client.post("/auth/signup", json=dict(email=f"o{datetime.now(timezone.utc).timestamp():.0f}x@her360.test",
                                                  password="a-long-password")).json()
    H2 = {"Authorization": "Bearer " + other["token"]}
    for method, path in (("get", f"/safety/walk/{walk_id}"), ("post", f"/safety/walk/{walk_id}/cancel"),
                         ("post", f"/safety/walk/{walk_id}/sos"), ("post", f"/safety/walk/{walk_id}/arrived")):
        js = getattr(client, method)(path, headers=H2).json()
        assert js["status"] == "error" and js["warnings"][0]["code"] == "WALK_NOT_FOUND", path
    assert client.get(f"/safety/walk/{walk_id}", headers=H).json()["status"] == "success"   # still hers, untouched


def test_cannot_start_a_walk_or_sos_as_someone_else(client, user):
    uid, H = user
    assert _walk(client, "USR_001", H).status_code == 403
    assert client.post("/safety/sos", json=dict(user_id="someone_else", contacts=C["contacts"]), headers=H).status_code == 403


def test_sos_uses_saved_contacts(client, user):
    uid, H = user
    client.put(f"/safety/contacts/{uid}", json=C, headers=H)
    r = client.post("/safety/sos", json=dict(user_id=uid, fix=dict(lat=19.07, lon=72.87)), headers=H)
    assert r.status_code == 200 and r.json()["status"] == "success", r.text


def test_safety_context_only_yours_and_in_all_modules(client, user):
    uid, H = user
    assert client.get(f"/safety/context/{uid}", headers=H).status_code == 200
    assert client.get("/safety/context/USR_001", headers=H).status_code == 403
    allm = client.get("/integrated/me/all-modules", headers=H).json()
    assert allm["safety"]["submodule"] == "Safety"
    assert "location" not in str(allm["safety"]["details"])


# ---------- routes added in the 18 Dec Safety push ----------
def _other(client):
    r = client.post("/auth/signup", json=dict(email=f"p{datetime.now(timezone.utc).timestamp()}@her360.test".replace(".", "", 1),
                                              password="a-long-password")).json()
    return {"Authorization": "Bearer " + r["token"]}


def test_personal_calibration_only_yours(client, user):
    uid, H = user
    assert client.get(f"/safety/personal/{uid}", headers=H).status_code == 200
    assert client.get("/safety/personal/USR_001", headers=H).status_code == 403
    assert client.delete("/safety/personal/someone_else", headers=H).status_code == 403


def test_practice_scoring_only_as_yourself(client, user):
    uid, H = user
    files = {"file": ("c.wav", b"RIFF0000WAVE", "audio/wav")}
    assert client.post("/safety/live/score", data={"user_id": "someone_else"}, files=files, headers=H).status_code == 403
    r = client.post("/safety/live/score", data={"user_id": uid}, files=files, headers=H)
    assert r.status_code == 200                      # reaches Safety (no model here: MODEL_NOT_LOADED envelope)


def test_help_words_only_on_your_own_walk(client, user):
    uid, H = user
    client.put(f"/safety/contacts/{uid}", json=C, headers=H)
    wid = _walk(client, uid, H).json()["result"]["walk_id"]
    assert client.post(f"/safety/walk/{wid}/speech", json={"text": "hello"}, headers=H).json()["status"] == "success"
    js = client.post(f"/safety/walk/{wid}/speech", json={"text": "bachao"}, headers=_other(client)).json()
    assert js["warnings"][0]["code"] == "WALK_NOT_FOUND"


def test_demo_page_is_open_and_has_the_login_box(client):
    r = client.get("/safety/demo")
    assert r.status_code == 200 and 'id="h360login"' in r.text and "Bearer" in r.text


def test_demo_outbox_only_in_demo_mode(client, user, monkeypatch):
    _, H = user
    from gateway import safety_bridge
    monkeypatch.setattr(safety_bridge, "DEMO_MODE", False)
    assert client.get("/safety/demo/outbox", headers=H).status_code == 404
    monkeypatch.setattr(safety_bridge, "DEMO_MODE", True)
    assert client.get("/safety/demo/outbox").status_code == 401           # still needs login
    assert client.get("/safety/demo/outbox", headers=H).status_code == 200


def test_automatic_mode_only_for_own_id(client, user):
    uid, H = user
    assert client.get(f"/safety/auto/{uid}").status_code == 401
    assert client.post("/safety/auto/someone_else/location", json={"lat": 1, "lon": 1}, headers=H).status_code == 403
    client.put(f"/safety/contacts/{uid}", json=C, headers=H)
    assert client.put(f"/safety/auto/{uid}", json={}, headers=H).json()["result"]["automatic"] is True
