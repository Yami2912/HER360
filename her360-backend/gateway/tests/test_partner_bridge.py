"""Yami's participation.py through the gateway, and the two gaps closed in partner_bridge.py."""
import uuid
from datetime import datetime, timedelta, timezone


def signup(client):
    r = client.post("/auth/signup", json=dict(email=f"p{uuid.uuid4().hex[:8]}@her360.test", password="a-long-password", name="P"))
    return r.json()["user"]["id"], {"Authorization": "Bearer " + r.json()["token"]}


def connect(client):
    (her, h), (him, p) = signup(client), signup(client)
    inv = client.post("/partner/invitations", headers=h, json=dict(invitee_user_id=him, expires_in_hours=24)).json()
    r = client.post(f"/partner/invitations/{inv['invitation_id']}/respond", headers=p,
                    json=dict(decision="accept", invite_token=inv["invite_token"]))
    assert r.status_code == 200, r.text
    return her, h, him, p


def grant(client, h, cat, **body):
    assert client.put(f"/partner/permissions/{cat}", headers=h, json=body).status_code == 200


def share(client, h, cat, payload):
    return client.post("/partner/events", headers=h, json=dict(category=cat, source_ref="t", payload=payload))


def test_dashboard_shows_only_what_she_allows_now(client):
    her, h, him, p = connect(client)
    d = client.get("/partner/dashboard", headers=p).json()
    assert d["shared_events"] == [] and d["shared_tasks"] == []
    grant(client, h, "cycle_updates"); grant(client, h, "shared_tasks_activities")
    assert share(client, h, "cycle_updates", dict(cycle_day=3, symptoms="cramps")).status_code == 201
    assert client.post("/partner/tasks", headers=h, json=dict(title="Buy a heating pad")).status_code == 201
    d = client.get("/partner/dashboard", headers=p).json()
    assert d["shared_events"][0]["safe_payload"] == {"cycle_day": 3}
    assert d["shared_tasks"][0]["title"] == "Buy a heating pad"
    client.delete("/partner/permissions/cycle_updates", headers=h)
    d = client.get("/partner/dashboard", headers=p).json()
    assert d["shared_events"] == [] and len(d["shared_tasks"]) == 1
    client.delete("/partner/connection", headers=h)
    assert client.get("/partner/dashboard", headers=p).status_code == 403


def test_dashboard_and_transparency_belong_to_the_right_person(client):
    her, h, him, p = connect(client)
    assert client.get("/partner/dashboard", headers=h).status_code == 403          # she is not the partner
    assert client.get("/partner/transparency", headers=p).status_code == 404       # he cannot read her settings
    assert client.get("/partner/dashboard").status_code == 401
    assert client.get("/partner/transparency", headers=signup(client)[1]).status_code == 404


def test_transparency_lists_fields_and_marks_expired(client):
    her, h, him, p = connect(client)
    grant(client, h, "reminders")
    grant(client, h, "cycle_updates", expires_at=(datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat())
    cats = {c["category"]: c for c in client.get("/partner/transparency", headers=h).json()["categories"]}
    assert len(cats) == 7 and cats["reminders"]["state"] == "granted"
    assert cats["cycle_updates"]["state"] == "expired"
    assert "epds_answers" in cats["ppd_information"]["excluded_fields"]


def test_only_the_two_people_can_deliver_a_reminder(client):
    her, h, him, p = connect(client)
    grant(client, h, "reminders")
    n = client.post("/partner/notifications", headers=h, json=dict(recipient_user_id=him, category="reminders", message_id="m")).json()
    assert client.post(f"/partner/notifications/{n['id']}/deliver", headers=signup(client)[1]).status_code == 404
    assert client.post(f"/partner/notifications/{n['id']}/deliver", headers=h).json()["status"] == "delivered"


def test_loss_stops_pregnancy_updates_without_a_flag(client):
    her, h, him, p = connect(client)
    grant(client, h, "pregnancy_updates")
    assert share(client, h, "pregnancy_updates", dict(week_number=9)).status_code == 201
    n = client.post("/partner/notifications", headers=h, json=dict(recipient_user_id=him, category="pregnancy_updates", message_id="m")).json()
    assert client.put("/integrated/me/reproductive-state", headers=h, json=dict(reproductive_state="loss_confirmed")).status_code == 200
    assert share(client, h, "pregnancy_updates", dict(week_number=10)).status_code == 403
    assert client.post(f"/partner/notifications/{n['id']}/deliver", headers=h).json()["status"] == "suppressed"


def test_recovery_protocol_loads_and_never_changes_the_state():
    """recovery_protocol.py is in the backend but has no route yet (it keeps its data in memory; see CHANGES.md)."""
    import sys
    from gateway import config
    folder = str(config.HEALTHCARE / "models" / "fertility" / "loss_sensitive_protocol")
    sys.path.insert(0, folder)
    try:
        import loss_protocol as lp, recovery_protocol as rp
    finally:
        sys.path.remove(folder)
    s, r = lp.ProtocolStore(), rp.RecoveryStore()
    lp.register_pregnancy(s, "u", actor="user", confirmation=True)
    out = rp.update_recovery_profile(r, s, "u", actor="user", support_preference=["emotional_support"])
    assert out["status"] == "applied" and s.records["u"].workflow_state == "active_pregnancy"
    assert rp.update_recovery_profile(r, s, "u", actor="partner")["status"] == "rejected"
    lp.confirm_loss(s, "u", actor="user", confirmation=True)
    assert len(rp.get_enriched_resources(s, "u")["resources"]) == 6
