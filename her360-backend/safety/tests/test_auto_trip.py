"""Automatic Walk With Me: trips start and end from location alone."""
import pytest
from fastapi.testclient import TestClient

from safety.backend import safety_api
from safety.backend.safety_app import app

HOME = (19.0330, 73.0297)
U = "/safety/auto/au"


@pytest.fixture
def api(model_dir, clock):
    safety_api.reset(model_dir=model_dir, clock=clock)
    c = TestClient(app)
    c.put("/safety/contacts/au", json={"contacts": [{"name": "Riya", "phone": "+91 98765 43210"}]})
    return c


def fix(api, metres, acc=10):
    return api.post(U + "/location", json={"lat": HOME[0] + metres / 111_195, "lon": HOME[1], "accuracy_m": acc}).json()["result"]


def on(api, **kw):
    return api.put(U, json={"safe_places": [{"lat": HOME[0], "lon": HOME[1]}], **kw}).json()


def leave(api):
    fix(api, 0); fix(api, 200)
    return fix(api, 300)


def test_needs_contacts_and_setup(api):
    assert api.put("/safety/auto/nobody", json={}).json()["warnings"][0]["code"] == "NO_CONTACTS"
    assert api.post(U + "/location", json={"lat": 1, "lon": 1}).json()["warnings"][0]["code"] == "AUTO_OFF"


def test_starts_when_travelling_and_ends_at_home_without_messages(api, clock):
    on(api)
    assert not fix(api, 0)["travelling"] and not fix(api, 120)["travelling"]
    r = leave(api)
    assert r["travelling"] and r["listen"] and r["walk"]["state"] == "active"
    clock.advance(minutes=5); assert fix(api, 2000)["travelling"]
    clock.advance(minutes=5); assert fix(api, 20)["travelling"]             # just arrived
    clock.advance(seconds=70); r = fix(api, 10)
    assert not r["travelling"] and not r["listen"] and safety_api.NOTIFIER.outbox == []
    assert leave(api)["travelling"]                                         # and again next time


def test_gps_jump_or_bad_fix_does_not_start(api):
    on(api); fix(api, 0)
    assert not fix(api, 5000, acc=900)["travelling"]
    assert not fix(api, 400)["travelling"] and not fix(api, 5)["travelling"] and not fix(api, 400)["travelling"]


def test_traffic_jam_and_long_trip_alert_nobody(api, clock):
    on(api); leave(api)
    for _ in range(15):
        clock.advance(minutes=1); r = fix(api, 3000)
    assert r["walk"]["state"] == "active"
    for k in range(150):
        clock.advance(minutes=5); r = fix(api, 4000 + 1000 * k)
    assert r["walk"]["state"] == "active" and safety_api.NOTIFIER.outbox == []


def test_settling_somewhere_else_ends_and_leaving_it_starts_again(api, clock):
    on(api); leave(api)
    for _ in range(22):
        clock.advance(minutes=1); r = fix(api, 9000)
    assert not r["travelling"]
    fix(api, 9300); assert fix(api, 9500)["travelling"]


def test_help_word_on_automatic_trip_alerts_contacts(api, clock):
    on(api); wid = leave(api)["walk"]["walk_id"]
    assert api.post(f"/safety/walk/{wid}/speech", json={"text": "help help"}).json()["result"]["state"] == "countdown"
    clock.advance(seconds=11)
    assert fix(api, 400)["walk"]["state"] == "alerted" and len(safety_api.NOTIFIER.outbox) == 1


def test_turning_off_needs_pin_and_duress_pin_alerts_silently(api):
    on(api, safety_pin="1234", duress_pin="9999"); leave(api)
    assert on(api)["warnings"][0]["code"] == "AUTO_ALREADY_ON"              # cannot be replaced to drop the PIN
    r = api.post(U + "/off", json={"pin": "0000"}).json()
    assert r["warnings"][0]["code"] == "PIN_WRONG" and r["result"]["automatic"]
    normal = api.post(U + "/off", json={"pin": "1234"}).json()["result"]
    assert not normal["automatic"] and safety_api.NOTIFIER.outbox == []
    on(api, safety_pin="1234", duress_pin="9999"); fix(api, 0)
    assert api.post(U + "/off", json={"pin": "9999"}).json()["result"] == normal
    assert len(safety_api.NOTIFIER.outbox) == 1
