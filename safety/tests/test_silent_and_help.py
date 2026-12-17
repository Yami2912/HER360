"""Silent safeguards (duress PIN, check-ins, stopped / off-route), saved contacts and report help."""
import pytest
from fastapi.testclient import TestClient

from safety.backend import safety_api
from safety.backend.drivers import StubNotifier
from safety.backend.safety_app import app
from safety.backend.schemas import Contact, GeoFix
from safety.backend.walk import (CHECKIN_REPLY_S, MAX_PIN_TRIES, SafetyService, distance_m, walk_view)
from safety.ml.alarm import AlarmRule

FRIEND = Contact(name="Riya", phone="+91 98765 43210")
HOME = GeoFix(lat=18.5300, lon=73.8500)
START = GeoFix(lat=18.5204, lon=73.8567)        # about 1.3 km from HOME


def svc(clock):
    return SafetyService(StubNotifier(), AlarmRule(0.5, 3, 4, 10.0), clock=clock)


def start(s, **kw):
    return s.start_walk("u1", "Home", 30, [FRIEND], START, display_name="Asha", **kw)


def countdown(s, w):
    s.add_scores(w.walk_id, [0.9, 0.9, 0.9, 0.9])
    assert w.state == "countdown"


# ---------- PINs ----------
def test_safety_pin_cancels_and_wrong_pin_does_not(clock):
    s = svc(clock); w = start(s, safety_pin="2468", duress_pin="1357")
    countdown(s, w)
    s.cancel_countdown(w.walk_id, "0000")
    assert w.state == "countdown" and w.pin_tries == 1
    s.cancel_countdown(w.walk_id, "2468")
    assert w.state == "active" and s.notifier.messages == []


def test_duress_pin_looks_like_cancel_but_alerts_contacts(clock):
    s = svc(clock); w = start(s, safety_pin="2468", duress_pin="1357")
    countdown(s, w)
    s.cancel_countdown(w.walk_id, "1357")
    view = walk_view(w, s)
    assert view["state"] == "active" and view["screen_message"] == "Walk in progress"
    assert view["contacts_notified"] == 0 and view["suggested_actions"] == [] and view["share_link"] is None
    assert len(s.notifier.messages) == 1 and "maps.google.com" in s.notifier.messages[0]


def test_duress_pin_on_arrival_shows_ended_but_alerts(clock):
    s = svc(clock); w = start(s, safety_pin="2468", duress_pin="1357")
    s.arrived(w.walk_id, "1357")
    assert walk_view(w, s)["screen_message"] == "Walk ended"
    assert "reached" not in s.notifier.messages[0] and "maps.google.com" in s.notifier.messages[0]


def test_too_many_wrong_pins_alert(clock):
    s = svc(clock); w = start(s, safety_pin="2468")
    countdown(s, w)
    for _ in range(MAX_PIN_TRIES):
        s.cancel_countdown(w.walk_id, "1111")
    assert w.state == "alerted"


def test_pin_setup_rules(clock):
    s = svc(clock)
    with pytest.raises(ValueError):
        start(s, duress_pin="1357")
    with pytest.raises(ValueError):
        start(s, safety_pin="1357", duress_pin="1357")


# ---------- silent check-ins ----------
def test_missed_checkin_alerts_and_answered_one_does_not(clock):
    s = svc(clock); w = start(s, checkin_every_min=5)
    clock.advance(minutes=5); s.tick(w.walk_id)
    assert w.state == "countdown" and walk_view(w, s)["screen_message"] == "Check-in pending"
    s.checkin_ok(w.walk_id)
    assert w.state == "active"
    clock.advance(minutes=5); s.tick(w.walk_id)
    clock.advance(seconds=CHECKIN_REPLY_S + 1); s.tick(w.walk_id)
    assert w.state == "alerted"


# ---------- movement rules ----------
def test_stopped_too_long_starts_checkin_once(clock):
    s = svc(clock); w = start(s, destination_fix=HOME)
    for _ in range(30):                                   # 10 minutes standing still, a fix every 20 s
        clock.advance(seconds=20); s.update_location(w.walk_id, START)
        if w.state == "countdown":
            break
    assert w.state == "countdown" and w.countdown_reason == "stopped"
    s.cancel_countdown(w.walk_id)
    clock.advance(seconds=20); s.update_location(w.walk_id, START)
    assert w.state == "active"                             # not again until she moves


def test_walking_normally_never_triggers(clock):
    s = svc(clock); w = start(s, destination_fix=HOME)
    for i in range(1, 31):                                 # walks straight towards home
        f = i / 30
        clock.advance(seconds=20)
        s.update_location(w.walk_id, GeoFix(lat=START.lat + f * (HOME.lat - START.lat),
                                            lon=START.lon + f * (HOME.lon - START.lon)))
    assert w.state == "active"


def test_no_stop_alarm_at_destination(clock):
    s = svc(clock); w = start(s, destination_fix=HOME)
    for _ in range(40):
        clock.advance(seconds=20); s.update_location(w.walk_id, HOME)
    assert w.state == "active"


def test_off_route_starts_checkin(clock):
    s = svc(clock); w = start(s, destination_fix=HOME)
    away = GeoFix(lat=START.lat - 0.008, lon=START.lon + 0.004)     # roughly 1 km in the wrong direction
    assert distance_m(away, HOME) > distance_m(START, HOME) + 500
    clock.advance(seconds=20); s.update_location(w.walk_id, away)
    assert w.state == "countdown" and w.countdown_reason == "off_route"


# ---------- API: contacts, PINs, report help ----------
@pytest.fixture
def api(model_dir, clock):
    safety_api.reset(model_dir=model_dir, clock=clock)
    return TestClient(app)


def test_saved_contacts_used_and_emergency_numbers_refused(api):
    r = api.put("/safety/contacts/u9", json={"contacts": [{"name": "Police", "phone": "112"}]}).json()
    assert r["status"] == "error" and r["warnings"][0]["code"] == "EMERGENCY_NUMBER_NOT_A_CONTACT"
    r = api.post("/safety/walk/start", json={"user_id": "u9", "destination_label": "Home", "eta_minutes": 20}).json()
    assert r["warnings"][0]["code"] == "NO_CONTACTS"
    api.put("/safety/contacts/u9", json={"contacts": [{"name": "Riya", "phone": "+91 98765 43210"}]})
    assert api.get("/safety/contacts/u9").json()["result"]["count"] == 1
    r = api.post("/safety/walk/start", json={"user_id": "u9", "destination_label": "Home", "eta_minutes": 20}).json()
    assert r["status"] == "success"
    assert api.post("/safety/sos", json={"user_id": "u9"}).json()["result"]["contacts_notified"] == 1


def test_api_duress_cancel_is_indistinguishable(api):
    api.put("/safety/contacts/u8", json={"contacts": [{"name": "Riya", "phone": "+91 98765 43210"}]})
    wid = api.post("/safety/walk/start", json={"user_id": "u8", "destination_label": "Home", "eta_minutes": 20,
                                               "safety_pin": "2468", "duress_pin": "1357"}).json()["result"]["walk_id"]
    safety_api.SERVICE.add_scores(wid, [0.99] * 4)
    bad = api.post(f"/safety/walk/{wid}/cancel", json={"pin": "0000"}).json()
    assert bad["warnings"][0]["code"] == "PIN_WRONG"
    duress = api.post(f"/safety/walk/{wid}/cancel", json={"pin": "1357"}).json()
    assert duress["warnings"] == [] and duress["result"]["screen_message"] == "Walk in progress"
    assert len(safety_api.NOTIFIER.messages) == 1
    assert api.post("/safety/walk/start", json={"user_id": "u8", "destination_label": "Home", "eta_minutes": 20,
                                                "safety_pin": "12"}).status_code == 422


def test_report_help(api):
    r = api.get("/safety/help/report").json()
    keys = {x["key"] for x in r["result"]["situations"]}
    assert {"street_harassment", "stalking", "workplace", "cyber", "domestic"} <= keys
    w = api.get("/safety/help/report", params={"situation": "workplace"}).json()["result"]
    assert w["handoff"]["module"] == "career" and w["needs_expert_review"]
    minor = api.get("/safety/help/report", params={"situation": "stalking", "age": 16}).json()["result"]
    assert minor["steps"][0]["key"] == "tell_trusted_adult"
    assert api.get("/safety/help/report", params={"situation": "x"}).json()["status"] == "error"
