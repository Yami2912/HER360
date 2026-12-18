"""
HER360 Safety: drivers for sending alerts, with stubs for tests and the viva demo.

Why drivers: the same Safety logic can send through a stub (prints and stores messages), Firebase push (free tier),
or, later, a paid SMS gateway, without changing anything else. Which one is used is a setting, not code.

Hard rule enforced here, for every driver: code never sends a message to, or calls, a real emergency number
(112, 100, 101, 102, 108, 181, 1091, 1098, 1930, 14567). The app only *opens the dialler* with 112 filled in and the
user presses Call herself. During testing and the demo, contacts are teammates' phones or the stub.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import List, Optional, Protocol

from .schemas import Contact, now_iso

log = logging.getLogger("her360.safety")

EMERGENCY_NUMBERS = {"112", "100", "101", "102", "108", "181", "1091", "1098", "1930", "14567"}


class EmergencyNumberBlocked(ValueError):
    """Raised when code tries to message or call an emergency service number directly."""


def _digits(phone: Optional[str]) -> str:
    return re.sub(r"\D", "", phone or "")


def is_emergency_number(phone: Optional[str]) -> bool:
    d = _digits(phone)
    if d.startswith("91") and len(d) > 2 and d[2:] in EMERGENCY_NUMBERS:   # +91 112
        d = d[2:]
    return d in EMERGENCY_NUMBERS


@dataclass
class Delivery:
    contact: str
    channel: str               # "stub", "push", "sms"
    delivered: bool
    detail: str = ""
    at: str = field(default_factory=now_iso)


class Notifier(Protocol):
    name: str

    def send(self, to: Contact, message: str) -> Delivery: ...


def guard(to: Contact) -> None:
    if is_emergency_number(to.phone):
        raise EmergencyNumberBlocked(
            f"Refusing to message emergency number {to.phone!r} from code; the app opens the dialler instead.")


class StubNotifier:
    """Stores every message in memory and logs it. Used by tests and the laptop demo."""
    name = "stub"

    def __init__(self) -> None:
        self.outbox: List[Delivery] = []
        self.messages: List[str] = []

    def send(self, to: Contact, message: str) -> Delivery:
        guard(to)
        d = Delivery(contact=to.name, channel="stub", delivered=True, detail=message[:80])
        self.outbox.append(d)
        self.messages.append(message)
        log.info("[STUB ALERT to %s] %s", to.name, message)
        return d


class FirebasePushNotifier:
    """Push notification through Firebase Cloud Messaging (free). Needs `firebase_admin` and a service-account
    key on the server, and the contact's push token from the HER360 app. Contacts without the app are skipped,
    and the phone's SMS fallback covers them. Not used in tests."""
    name = "firebase_push"

    def __init__(self, credentials_path: str) -> None:
        import firebase_admin  # imported here so the rest works without it
        from firebase_admin import credentials
        if not firebase_admin._apps:
            firebase_admin.initialize_app(credentials.Certificate(credentials_path))

    def send(self, to: Contact, message: str) -> Delivery:
        guard(to)
        if not to.push_token:
            return Delivery(contact=to.name, channel="push", delivered=False, detail="no push token; phone SMS fallback")
        from firebase_admin import messaging
        msg_id = messaging.send(messaging.Message(token=to.push_token,
                                                  notification=messaging.Notification(title="HER360 alert", body=message)))
        return Delivery(contact=to.name, channel="push", delivered=True, detail=msg_id)


def maps_link(lat: float, lon: float) -> str:
    return f"https://maps.google.com/?q={lat:.6f},{lon:.6f}"


def sms_fallback_text(user_display: str, lat: Optional[float], lon: Optional[float],
                      accuracy_m: Optional[float], at: Optional[str]) -> str:
    """The text the phone puts in a pre-filled SMS when there is no mobile data (works on Android and iOS).
    Short enough for one SMS where possible."""
    if lat is None or lon is None:
        return f"HER360: {user_display} may need help. Location not available. Please call her; if no answer, call 112."
    acc = f" (+-{int(accuracy_m)} m)" if accuracy_m else ""
    return f"HER360: {user_display} may need help. Last location{acc}: {maps_link(lat, lon)} . If no answer, call 112."
