"""
HER360 Safety F1: automatic Walk With Me. She sets it up once; after that nobody has to press Start.

The phone keeps sending her location. These are plain rules, no ML:
  - Home base = the place she has been staying at (the first fix, or where her last trip ended).
  - Travelling = LEAVE_FIXES location fixes in a row that are more than LEAVE_M from that place (GPS error added), and
    not inside one of her saved safe places. A walk then starts by itself and listening begins.
  - Trip over = she stays within SAFE_RADIUS_M of a saved safe place for SAFE_STAY_S, or stays anywhere else for
    STAY_MIN minutes. Listening stops. Her contacts are not messaged about ordinary trips.

An automatic trip has no destination and no ETA, so the "late" and "stopped too long" checks are off for it (a traffic
jam must not alert her family). Screams, help words, silent check-ins (if she chose them) and SOS work as in a manual walk.
Turning automatic mode off asks for her safety PIN if she set one; the duress PIN looks the same but alerts her contacts.
Only the last place and the current trip are kept, in memory: no location history is stored.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, List, Optional

from .schemas import Contact, GeoFix
from .walk import SafetyService, Walk, _hash_pin, distance_m

LEAVE_M = 150              # this far from where she was staying counts as "left"
LEAVE_FIXES = 2            # ... on this many fixes in a row (one GPS jump does not start a trip)
MAX_ACCURACY_M = 100       # fixes less certain than this are ignored
SAFE_RADIUS_M = 100        # inside a saved safe place
SAFE_STAY_S = 60           # seconds inside a safe place before the trip ends
STAY_RADIUS_M = 75         # "staying" anywhere else = every fix within this distance ...
STAY_MIN = 20              # ... for this many minutes (longer than a normal traffic stop)


@dataclass
class AutoGuard:
    user_id: str
    display_name: str = "Your contact"
    safe_places: List[GeoFix] = field(default_factory=list)
    checkin_every_min: Optional[int] = None
    pin_salt: str = field(default_factory=lambda: secrets.token_hex(8))
    pin_hash: Optional[str] = None
    duress_hash: Optional[str] = None
    base: Optional[GeoFix] = None              # where she is / was staying
    away: int = 0                              # fixes in a row away from the base
    walk_id: Optional[str] = None              # the running automatic trip
    still_at: Optional[GeoFix] = None          # during a trip: the place she may be stopping at
    still_since: Optional[datetime] = None
    in_safe: bool = False


class AutoTrips:
    def __init__(self, service: Callable[[], SafetyService]) -> None:
        self._service = service                # a function, because reset() replaces the service
        self.guards: Dict[str, AutoGuard] = {}

    # ---------- setup ----------
    def turn_on(self, user_id: str, display_name: str, safe_places: List[GeoFix], safety_pin: Optional[str],
                duress_pin: Optional[str], checkin_every_min: Optional[int]) -> AutoGuard:
        if duress_pin and not safety_pin:
            raise ValueError("A duress PIN needs a normal safety PIN too.")
        if duress_pin and duress_pin == safety_pin:
            raise ValueError("The duress PIN must be different from the safety PIN.")
        if user_id in self.guards:
            raise ValueError("Automatic mode is already on. Turn it off first to change its settings.")
        g = AutoGuard(user_id, display_name, list(safe_places), checkin_every_min)
        if safety_pin:
            g.pin_hash = _hash_pin(safety_pin, g.pin_salt)
        if duress_pin:
            g.duress_hash = _hash_pin(duress_pin, g.pin_salt)
        self.guards[user_id] = g
        return g

    def turn_off(self, user_id: str, pin: Optional[str]) -> bool:
        """False = wrong PIN (stays on). With the duress PIN it looks turned off, but her contacts are alerted."""
        g = self.guards.get(user_id)
        if g is None:
            return True
        service, w = self._service(), self.trip(g)
        probe = w or Walk("", user_id, "", [], service.clock(), service.clock(), False, "", pin_salt=g.pin_salt,
                          pin_hash=g.pin_hash, duress_hash=g.duress_hash)
        verdict = service.check_pin(probe, pin)
        if verdict == "wrong":
            return False
        if verdict == "duress":
            if w is None:                      # no trip running: open one only to send her last known place
                w = self._start(g, g.base)
            if w is not None and w.state != "ended" and not w.silent_alert:
                service._silent_alert(w, shown="ended")
        elif w is not None:
            self._end(g, w, g.still_at)
        del self.guards[user_id]
        return True

    # ---------- every location fix ----------
    def trip(self, g: AutoGuard) -> Optional[Walk]:
        w = self._service().walks.get(g.walk_id) if g.walk_id else None
        return w if w is not None and w.state != "ended" else None

    def on_fix(self, g: AutoGuard, fix: GeoFix) -> Optional[Walk]:
        """Feed one location. Returns the running trip, if any."""
        service, w = self._service(), self.trip(g)
        if g.walk_id and w is None:            # ended by "I'm home" since the last fix
            g.walk_id, g.base, g.away = None, fix, 0
        if (fix.accuracy_m or 0) > MAX_ACCURACY_M:
            return service.tick(w.walk_id) if w else None
        if w is None:
            return self._check_left(g, fix)
        w = service.update_location(w.walk_id, fix)
        self._check_arrived(g, w, fix)
        return self.trip(g)

    def _safe(self, g: AutoGuard, fix: GeoFix) -> bool:
        return any(distance_m(fix, p) <= SAFE_RADIUS_M for p in g.safe_places)

    def _check_left(self, g: AutoGuard, fix: GeoFix) -> Optional[Walk]:
        if g.base is None or self._safe(g, fix):
            g.base, g.away = fix, 0
            return None
        if distance_m(fix, g.base) <= LEAVE_M + (fix.accuracy_m or 0):
            g.away = 0
            return None
        g.away += 1
        return self._start(g, fix) if g.away >= LEAVE_FIXES else None

    def _start(self, g: AutoGuard, fix: Optional[GeoFix]) -> Optional[Walk]:
        contacts: List[Contact] = self.contacts_for(g.user_id)
        if not contacts:
            return None
        w = self._service().start_walk(g.user_id, "her trip", 600, contacts, fix, display_name=g.display_name,
                                       checkin_every_min=g.checkin_every_min, listen_audio=self.can_listen())
        w.auto = True
        w.pin_salt, w.pin_hash, w.duress_hash = g.pin_salt, g.pin_hash, g.duress_hash
        g.walk_id, g.still_at, g.still_since, g.in_safe = w.walk_id, fix, self._service().clock(), False
        return w

    def _check_arrived(self, g: AutoGuard, w: Walk, fix: GeoFix) -> None:
        now, safe = self._service().clock(), self._safe(g, fix)
        moved = g.still_at is None or distance_m(fix, g.still_at) > STAY_RADIUS_M
        if safe != g.in_safe or (moved and not safe):
            g.still_at, g.still_since, g.in_safe = fix, now, safe
            return
        stayed = (now - g.still_since).total_seconds()
        if w.state != "countdown" and stayed >= (SAFE_STAY_S if safe else STAY_MIN * 60):
            self._end(g, w, fix)

    def _end(self, g: AutoGuard, w: Walk, fix: Optional[GeoFix]) -> None:
        if w.state != "ended" and not w.silent_alert:
            w.state, w.ended_at, w.countdown_ends_at = "ended", self._service().clock(), None
        g.walk_id, g.base, g.away = None, fix, 0

    # set by safety_api (saved contacts live there; the gateway keeps them in PostgreSQL)
    contacts_for: Callable[[str], List[Contact]] = staticmethod(lambda uid: [])
    can_listen: Callable[[], bool] = staticmethod(lambda: True)
