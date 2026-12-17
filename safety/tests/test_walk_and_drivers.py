"""Rules for Walk Me Home, SOS, privacy and the never-message-emergency-numbers guard."""
import pytest

from safety.backend.drivers import (EmergencyNumberBlocked, StubNotifier, is_emergency_number,
                                    sms_fallback_text)
from safety.backend.schemas import Contact, GeoFix
from safety.backend.walk import SafetyService, walk_view
from safety.ml.alarm import AlarmRule

FRIEND = Contact(name="Riya", phone="+91 98765 43210")
FIX = GeoFix(lat=18.5204, lon=73.8567, accuracy_m=12)


def service(clock):
    return SafetyService(StubNotifier(), AlarmRule(0.5, 3, 4, 10.0), clock=clock)


# ---------- emergency-number guard ----------
@pytest.mark.parametrize("num", ["112", "+91 112", "+91-112", "1930", "181", "1098", "100", "108"])
def test_emergency_numbers_are_recognised(num):
    assert is_emergency_number(num)


@pytest.mark.parametrize("num", ["+91 98765 43210", "9112345678", "", None])
def test_normal_numbers_are_not_blocked(num):
    assert not is_emergency_number(num)


def test_code_never_messages_112():
    with pytest.raises(EmergencyNumberBlocked):
        StubNotifier().send(Contact(name="police", phone="112"), "test")


def test_sms_fallback_has_map_link_and_no_reason():
    t = sms_fallback_text("Asha", 18.52, 73.85, 12, None)
    assert "https://maps.google.com/?q=18.520000,73.850000" in t
    assert "scream" not in t.lower() and "detected" not in t.lower()


def test_sms_fallback_without_location():
    assert "Location not available" in sms_fallback_text("Asha", None, None, None, None)


# ---------- walk ----------
def test_sustained_scream_starts_countdown_then_alerts(clock):
    s = service(clock)
    w = s.start_walk("u1", "Home", 20, [FRIEND], FIX, display_name="Asha")
    s.add_scores(w.walk_id, [0.1, 0.9, 0.9, 0.9])
    assert w.state == "countdown"
    assert walk_view(w, s)["screen_message"] == "Check-in pending"          # never says why
    clock.advance(seconds=11)
    s.tick(w.walk_id)
    assert w.state == "alerted" and len(s.notifier.outbox) == 1
    assert "Asha" in s.notifier.messages[0] and "maps.google.com" in s.notifier.messages[0]


def test_single_loud_window_does_not_start_countdown(clock):
    s = service(clock)
    w = s.start_walk("u1", "Home", 20, [FRIEND])
    s.add_scores(w.walk_id, [0.1, 0.95, 0.1, 0.1, 0.2])
    assert w.state == "active"


def test_vote_spans_audio_chunks(clock):
    s = service(clock)
    w = s.start_walk("u1", "Home", 20, [FRIEND])
    s.add_scores(w.walk_id, [0.1, 0.9])
    s.add_scores(w.walk_id, [0.9, 0.9])
    assert w.state == "countdown"


def test_cancel_returns_to_walk_and_counts_false_alarm(clock):
    s = service(clock)
    w = s.start_walk("u1", "Home", 20, [FRIEND])
    s.add_scores(w.walk_id, [0.9] * 4)
    s.cancel_countdown(w.walk_id)
    clock.advance(seconds=30)
    s.tick(w.walk_id)
    assert w.state == "active" and w.false_alarms_cancelled == 1 and s.notifier.outbox == []


def test_overdue_walk_starts_checkin_then_alerts(clock):
    s = service(clock)
    w = s.start_walk("u1", "Hostel", 15, [FRIEND], FIX)
    clock.advance(minutes=15 + 9)
    assert s.tick(w.walk_id).state == "active"            # still within the 10-min grace
    clock.advance(minutes=2)
    assert s.tick(w.walk_id).state == "countdown"
    clock.advance(seconds=121)
    assert s.tick(w.walk_id).state == "alerted"


def test_cancelling_overdue_checkin_extends_eta(clock):
    s = service(clock)
    w = s.start_walk("u1", "Hostel", 5, [FRIEND])
    clock.advance(minutes=16)
    s.tick(w.walk_id)
    s.cancel_countdown(w.walk_id)
    clock.advance(minutes=5)
    assert s.tick(w.walk_id).state == "active"


def test_arrived_tells_contacts_and_stops_listening(clock):
    s = service(clock)
    w = s.start_walk("u1", "Home", 20, [FRIEND], display_name="Asha")
    s.arrived(w.walk_id)
    s.add_scores(w.walk_id, [0.9] * 6)
    assert w.state == "ended" and "reached Home safely" in s.notifier.messages[0]


def test_sos_alerts_immediately_and_offers_dialler_not_auto_call(clock):
    s = service(clock)
    w = s.sos_now("u1", [FRIEND], FIX, display_name="Asha")
    v = walk_view(w, s)
    assert w.state == "alerted" and v["contacts_notified"] == 1
    assert v["suggested_actions"][0]["type"] == "open_dialer"


def test_audio_off_walk_ignores_scores(clock):
    s = service(clock)
    w = s.start_walk("u1", "Home", 20, [FRIEND], listen_audio=False)
    s.add_scores(w.walk_id, [0.9] * 6)
    assert w.state == "active"


# ---------- signal for other modules ----------
def test_safety_context_is_coarse_and_expires(clock):
    s = service(clock)
    assert s.safety_context("u1")["recent_safety_event"] is False
    s.sos_now("u1", [FRIEND], FIX)
    ctx = s.safety_context("u1")
    assert ctx == {"status": "ok", "commute_risk": "unknown", "recent_safety_event": True, "support_mode": True}
    clock.advance(days=8)
    assert s.safety_context("u1")["recent_safety_event"] is False


def test_paused_user_context_reveals_nothing(clock):
    s = service(clock)
    s.paused_users.add("u1")
    assert s.safety_context("u1") == {"status": "paused"}
