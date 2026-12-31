"""
HER360 Safety F1/F2: Walk Me Home sessions and SOS.

States of a walk:
  active          she is walking; audio windows are scored on the phone or posted here
  countdown       distress was detected (vote rule) or the ETA passed: a cancellable countdown is running
  alerted         countdown ran out, or she pressed SOS: trusted contacts were sent her location
  ended           she marked "I'm home" (contacts told she arrived) or ended the walk

Privacy rules (same spirit as Healthcare's paused state):
  - The phone shows only "Check-in pending" during a countdown; the reason (sound vs ETA) is never on screen.
  - Contacts get a location link and "may need help", never what was detected.
  - Audio is never stored. Only window scores (numbers) are kept, and only the last few.

Silent safeguards (for when she cannot scream or must stay quiet), all rules, no ML:
  - Safety PIN and duress PIN: cancelling a countdown, answering a check-in or marking "arrived" can ask for her PIN.
    The duress PIN looks exactly like a normal cancel on screen but silently alerts her contacts.
  - Silent check-ins: every N minutes the phone vibrates; if she does not tap "I'm OK", a countdown starts.
  - Stopped too long: no movement for STOP_MIN minutes away from the destination starts a check-in countdown.
  - Off route: moving clearly away from the destination (OFF_ROUTE_M beyond the closest point so far) does too.

The clock is injectable, so tests can move time forward without waiting.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Deque, Dict, List, Optional

from safety.ml.alarm import AlarmRule

from .drivers import Delivery, Notifier, maps_link, sms_fallback_text
from .schemas import Contact, GeoFix

COUNTDOWN_S = 10           # she can cancel within this time
ETA_GRACE_MIN = 10         # minutes after the ETA before the check-in countdown starts
CHECKIN_COUNTDOWN_S = 120  # longer countdown for an overdue walk (she may just be slow)
EVENT_MEMORY_DAYS = 7      # how long "recent_safety_event" stays true for other modules
CHECKIN_REPLY_S = 60       # silent check-in: time to tap "I'm OK" before contacts are alerted
STOP_MIN = 8               # minutes without moving (away from the destination) before a check-in
STOP_RADIUS_M = 40         # "not moving" = every fix in that time within this distance
ARRIVE_RADIUS_M = 100      # within this of the destination counts as arrived (no stop / off-route checks)
OFF_ROUTE_M = 500          # this much farther from the destination than her closest point so far -> check-in
TRACK_EVERY_S = 20         # keep one location point per 20 s for the movement rules
MAX_PIN_TRIES = 3          # wrong PIN this many times during one countdown -> contacts alerted

Clock = Callable[[], datetime]


def distance_m(a: GeoFix, b: GeoFix) -> float:
    """Great-circle distance in metres (haversine)."""
    r = 6_371_000.0
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _hash_pin(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 100_000).hex()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Walk:
    walk_id: str
    user_id: str
    destination_label: str
    contacts: List[Contact]
    started_at: datetime
    eta_at: datetime
    listen_audio: bool
    share_token: str
    display_name: str = "Your contact"
    state: str = "active"
    countdown_ends_at: Optional[datetime] = None
    countdown_reason: Optional[str] = None          # "sound" | "eta" | "sos" (internal only)
    last_fix: Optional[GeoFix] = None
    recent_scores: Deque[float] = field(default_factory=lambda: deque(maxlen=8))
    last_alarm_at: Optional[datetime] = None
    windows_scored: int = 0
    false_alarms_cancelled: int = 0
    deliveries: List[Delivery] = field(default_factory=list)
    ended_at: Optional[datetime] = None
    # silent safeguards
    pin_salt: str = field(default_factory=lambda: secrets.token_hex(8))
    pin_hash: Optional[str] = None
    duress_hash: Optional[str] = None
    silent_alert: bool = False                 # alerted by duress PIN: the screen must not show it
    shown_state: Optional[str] = None          # what the screen shows during a silent alert
    pin_tries: int = 0
    checkin_every_min: Optional[int] = None
    next_checkin_at: Optional[datetime] = None
    destination_fix: Optional[GeoFix] = None
    track: Deque = field(default_factory=lambda: deque(maxlen=60))   # (server time, fix), last ~minutes only
    closest_m: Optional[float] = None
    stop_flagged: bool = False                 # one check-in per stop until she moves again
    off_route_flagged: bool = False
    rule: Optional[AlarmRule] = None           # her personal calibrated rule (live mode); None = service default
    auto: bool = False                         # started by itself (auto_trip.py): no destination, no ETA
    trigger_note: Optional[str] = None         # internal only (e.g. which help word); never shown on her screen


class SafetyService:
    def __init__(self, notifier: Notifier, rule: Optional[AlarmRule] = None, clock: Clock = utcnow,
                 share_base_url: str = "https://her360.example/track") -> None:
        self.notifier = notifier
        self.rule = rule or AlarmRule()
        self.clock = clock
        self.share_base_url = share_base_url
        self.walks: Dict[str, Walk] = {}
        self.events: Dict[str, List[datetime]] = {}   # user_id -> alert times (for safety_context)
        self.paused_users: set[str] = set()
        self._lock = threading.Lock()

    # ---------- walks ----------
    def start_walk(self, user_id: str, destination_label: str, eta_minutes: int, contacts: List[Contact],
                   start_fix: Optional[GeoFix] = None, listen_audio: bool = True,
                   display_name: str = "Your contact", safety_pin: Optional[str] = None,
                   duress_pin: Optional[str] = None, checkin_every_min: Optional[int] = None,
                   destination_fix: Optional[GeoFix] = None) -> Walk:
        if duress_pin and not safety_pin:
            raise ValueError("A duress PIN needs a normal safety PIN too.")
        if duress_pin and duress_pin == safety_pin:
            raise ValueError("The duress PIN must be different from the safety PIN.")
        now = self.clock()
        w = Walk(walk_id=secrets.token_hex(8), user_id=user_id, destination_label=destination_label,
                 contacts=list(contacts), started_at=now, eta_at=now + timedelta(minutes=eta_minutes),
                 listen_audio=listen_audio, share_token=secrets.token_urlsafe(12), last_fix=start_fix,
                 display_name=display_name, checkin_every_min=checkin_every_min, destination_fix=destination_fix)
        if safety_pin:
            w.pin_hash = _hash_pin(safety_pin, w.pin_salt)
        if duress_pin:
            w.duress_hash = _hash_pin(duress_pin, w.pin_salt)
        if checkin_every_min:
            w.next_checkin_at = now + timedelta(minutes=checkin_every_min)
        if start_fix:
            self._record_fix(w, start_fix)
        w.recent_scores = deque(maxlen=max(self.rule.n, 8))
        with self._lock:
            self.walks[w.walk_id] = w
        return w

    def get(self, walk_id: str) -> Walk:
        if walk_id not in self.walks:
            raise KeyError(walk_id)
        return self.walks[walk_id]

    def share_link(self, w: Walk) -> str:
        return f"{self.share_base_url}/{w.share_token}"

    def update_location(self, walk_id: str, fix: GeoFix) -> Walk:
        w = self.get(walk_id)
        w.last_fix = fix
        self._record_fix(w, fix)
        w = self.tick(walk_id)
        if w.state == "active" and not w.auto:
            self._check_movement(w)
        return w

    def check_pin(self, w: Walk, pin: Optional[str]) -> str:
        """'ok', 'duress', 'wrong', or 'ok' when she set no PIN. Constant-time comparison."""
        if not w.pin_hash:
            return "ok"
        if not pin:
            return "wrong"
        h = _hash_pin(pin, w.pin_salt)
        if w.duress_hash and hmac.compare_digest(h, w.duress_hash):
            return "duress"
        return "ok" if hmac.compare_digest(h, w.pin_hash) else "wrong"

    def add_scores(self, walk_id: str, scores: List[float]) -> Walk:
        """Feed window scores in time order. Starts a countdown when the vote rule fires
        (k of the last n windows above threshold), at most once per refractory period."""
        w = self.tick(walk_id)
        if w.state != "active" or not w.listen_audio:
            return w
        r = w.rule or self.rule
        for s in scores:
            w.recent_scores.append(float(s))
            w.windows_scored += 1
            above = sum(x >= r.threshold for x in list(w.recent_scores)[-r.n:])   # only the last n windows vote
            now = self.clock()
            cooled = w.last_alarm_at is None or (now - w.last_alarm_at).total_seconds() >= r.refractory_s
            if above >= r.k and cooled:
                w.last_alarm_at = now
                self._start_countdown(w, "sound", COUNTDOWN_S)
                break
        return w

    def help_word(self, walk_id: str, phrase: str) -> Walk:
        """Speech recogniser heard a help word ("help", "bachao", ...): same cancellable countdown as a scream."""
        w = self.tick(walk_id)
        if w.state == "active":
            w.trigger_note = phrase
            self._start_countdown(w, "keyword", COUNTDOWN_S)
        return w

    def cancel_countdown(self, walk_id: str, pin: Optional[str] = None) -> Walk:
        """She is fine. Counted as a false alarm (useful feedback for the model), walk continues.
        With a PIN set: the safety PIN cancels; the duress PIN *looks* like a cancel but alerts contacts silently;
        a wrong PIN is refused (after MAX_PIN_TRIES wrong tries, contacts are alerted)."""
        w = self.get(walk_id)
        if w.state == "countdown":
            verdict = self.check_pin(w, pin)
            if verdict == "wrong":
                w.pin_tries += 1
                if w.pin_tries >= MAX_PIN_TRIES:
                    self._alert(w, "pin_tries")
                return w
            if verdict == "duress":
                self._silent_alert(w, shown="active")
                return w
            w.pin_tries = 0
            w.state, w.countdown_ends_at = "active", None
            if w.countdown_reason == "sound":
                w.false_alarms_cancelled += 1
            if w.countdown_reason == "eta":
                w.eta_at = self.clock() + timedelta(minutes=ETA_GRACE_MIN)   # give her more time
            if w.countdown_reason == "checkin" and w.checkin_every_min:
                w.next_checkin_at = self.clock() + timedelta(minutes=w.checkin_every_min)
            w.countdown_reason = None
            w.recent_scores.clear()
        return w

    def sos(self, walk_id: str) -> Walk:
        w = self.get(walk_id)
        if w.state != "ended":
            self._alert(w, "sos")
        return w

    def checkin_ok(self, walk_id: str, pin: Optional[str] = None) -> Walk:
        """She tapped "I'm OK" on a silent check-in (or any time, to push the next one back)."""
        w = self.get(walk_id)
        if w.state == "countdown":
            return self.cancel_countdown(walk_id, pin)
        if w.state == "active":
            verdict = self.check_pin(w, pin)
            if verdict == "duress":
                self._silent_alert(w, shown="active")
            elif verdict == "ok" and w.checkin_every_min:
                w.next_checkin_at = self.clock() + timedelta(minutes=w.checkin_every_min)
        return w

    def arrived(self, walk_id: str, pin: Optional[str] = None) -> Walk:
        """Ends the walk. With a PIN set, the duress PIN shows "Walk ended" but alerts contacts instead."""
        w = self.get(walk_id)
        if w.state != "ended" and not w.silent_alert:
            verdict = self.check_pin(w, pin)
            if verdict == "wrong":
                return w
            if verdict == "duress":
                self._silent_alert(w, shown="ended")
                return w
            for c in [] if w.auto else w.contacts:          # contacts were never told about an automatic trip
                w.deliveries.append(self.notifier.send(c, f"HER360: {w.display_name} has reached {w.destination_label} safely."))
            w.state, w.ended_at, w.countdown_ends_at = "ended", self.clock(), None
        return w

    def tick(self, walk_id: str) -> Walk:
        """Move the walk forward in time: countdown expiry -> alert; ETA overdue -> check-in countdown."""
        w = self.get(walk_id)
        now = self.clock()
        if w.state == "countdown" and w.countdown_ends_at and now >= w.countdown_ends_at:
            self._alert(w, w.countdown_reason or "sound")
        elif w.state == "active" and not w.auto and now >= w.eta_at + timedelta(minutes=ETA_GRACE_MIN):
            self._start_countdown(w, "eta", CHECKIN_COUNTDOWN_S)
        elif w.state == "active" and w.next_checkin_at and now >= w.next_checkin_at:
            self._start_countdown(w, "checkin", CHECKIN_REPLY_S)
        return w

    # ---------- standalone SOS (no walk running) ----------
    def sos_now(self, user_id: str, contacts: List[Contact], fix: Optional[GeoFix],
                display_name: str = "Your contact") -> Walk:
        w = self.start_walk(user_id, "SOS", 1, contacts, fix, listen_audio=False, display_name=display_name)
        self._alert(w, "sos")
        return w

    # ---------- other modules ----------
    def safety_context(self, user_id: str) -> Dict[str, object]:
        """Coarse signal for Career / Finance / Healthcare. No location, audio, times or reasons."""
        if user_id in self.paused_users:
            return {"status": "paused"}
        cutoff = self.clock() - timedelta(days=EVENT_MEMORY_DAYS)
        recent = any(t >= cutoff for t in self.events.get(user_id, []))
        return {"status": "ok", "commute_risk": "unknown", "recent_safety_event": recent, "support_mode": recent}

    # ---------- internals ----------
    def _record_fix(self, w: Walk, fix: GeoFix) -> None:
        now = self.clock()
        if not w.track or (now - w.track[-1][0]).total_seconds() >= TRACK_EVERY_S:
            w.track.append((now, fix))      # thinned, so 60 points cover ~20 minutes
        if w.destination_fix:
            d = distance_m(fix, w.destination_fix)
            w.closest_m = d if w.closest_m is None else min(w.closest_m, d)

    def _check_movement(self, w: Walk) -> None:
        """Stopped-too-long and off-route rules. Each fires once per episode, as a check-in countdown."""
        now, fix = self.clock(), w.last_fix
        if fix is None:
            return
        near_dest = w.destination_fix is not None and distance_m(fix, w.destination_fix) <= ARRIVE_RADIUS_M
        # stopped: every fix in the last STOP_MIN minutes within STOP_RADIUS_M of the latest one
        window = [f for t, f in w.track if (now - t).total_seconds() <= STOP_MIN * 60]
        spans = w.track and (now - w.track[0][0]).total_seconds() >= STOP_MIN * 60
        still = spans and len(window) >= 2 and all(distance_m(f, fix) <= STOP_RADIUS_M for f in window)
        if not still:
            w.stop_flagged = False
        elif not near_dest and not w.stop_flagged:
            w.stop_flagged = True
            self._start_countdown(w, "stopped", CHECKIN_COUNTDOWN_S)
            return
        # off route: clearly farther from the destination than the closest she has been
        if w.destination_fix and w.closest_m is not None:
            d = distance_m(fix, w.destination_fix)
            if d <= w.closest_m + OFF_ROUTE_M / 2:
                w.off_route_flagged = False
            elif d > w.closest_m + OFF_ROUTE_M and not w.off_route_flagged and not near_dest:
                w.off_route_flagged = True
                self._start_countdown(w, "off_route", CHECKIN_COUNTDOWN_S)

    def _silent_alert(self, w: Walk, shown: str) -> None:
        """Duress: contacts are alerted, the screen keeps showing `shown` ('active' or 'ended')."""
        self._alert(w, "duress")
        w.silent_alert, w.shown_state = True, shown

    def _start_countdown(self, w: Walk, reason: str, seconds: int) -> None:
        w.state, w.countdown_reason = "countdown", reason
        w.countdown_ends_at = self.clock() + timedelta(seconds=seconds)

    def _alert(self, w: Walk, reason: str) -> None:
        fix = w.last_fix
        lat, lon, acc = (fix.lat, fix.lon, fix.accuracy_m) if fix else (None, None, None)
        msg = sms_fallback_text(w.display_name, lat, lon, acc, fix.at if fix else None)
        msg += f" Live: {self.share_link(w)}"
        for c in w.contacts:
            w.deliveries.append(self.notifier.send(c, msg))
        w.state, w.countdown_ends_at, w.countdown_reason = "alerted", None, reason
        self.events.setdefault(w.user_id, []).append(self.clock())


def walk_view(w: Walk, service: SafetyService) -> Dict[str, object]:
    """What the phone and the API show. Never says why a countdown started. During a duress alert the screen
    shows what she chose to show (walk in progress / ended) and nothing about contacts or SOS."""
    if w.silent_alert:
        msg = {"active": "Walk in progress", "ended": "Walk ended"}[w.shown_state or "active"]
        return {"walk_id": w.walk_id, "state": w.shown_state or "active", "screen_message": msg,
                "countdown_seconds_left": None, "eta_at": w.eta_at.isoformat(timespec="seconds"),
                "share_link": None, "last_location_link": None, "contacts_notified": 0,
                "windows_scored": w.windows_scored, "suggested_actions": [], "pin_required": False}
    now = service.clock()
    left = max(0, int((w.countdown_ends_at - now).total_seconds())) if w.countdown_ends_at else None
    actions: List[Dict[str, str]] = []
    if w.state in ("countdown", "alerted"):
        actions.append({"type": "open_dialer", "number": "112", "note": "opens the dialler; she presses Call"})
    fix = w.last_fix
    return {
        "walk_id": w.walk_id,
        "state": w.state,
        "screen_message": {"active": "Walk in progress", "countdown": "Check-in pending",
                           "alerted": "Your contacts have your location", "ended": "Walk ended"}.get(w.state, w.state),
        "countdown_seconds_left": left,
        "eta_at": w.eta_at.isoformat(timespec="seconds"),
        "share_link": service.share_link(w),
        "last_location_link": maps_link(fix.lat, fix.lon) if fix else None,
        "contacts_notified": sum(d.delivered for d in w.deliveries),
        "windows_scored": w.windows_scored,
        "suggested_actions": actions,
        "pin_required": bool(w.pin_hash),
        "next_checkin_at": w.next_checkin_at.isoformat(timespec="seconds") if w.next_checkin_at else None,
    }
