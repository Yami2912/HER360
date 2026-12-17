"""
HER360 Fertility - Loss-Sensitive Protocol: inactivity monitor and check-ins (v0.1)

A check-in is a NOTIFICATION AND CONFIRMATION workflow. It is never a loss detector.

Rules enforced here
  - Inactivity can create a check-in. It can never change the pregnancy status.
  - Silence, non-response, a missed period or a partner can never count as confirmation.
  - Only the user can respond. A response of 'loss' only starts the explicit confirmation flow;
    the transition itself still needs loss_protocol.confirm_loss(confirmation=True).
  - Reminders follow an explicit policy (interval and maximum attempts) and then STOP.
  - Notifications are returned as message IDs with a generic lock-screen preview: no sensitive content.
  - A partner is only ever sent a neutral check-in notice, only with the user's specific prior permission
    (category 'inactivity_check_in_notification'), and never asked about or told the pregnancy or loss status.
  - Check-in activity is written to the extended event log, not to the 14-column audit template.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

import loss_protocol as lp
import partner_consent as pc

RESPONSES = ("pregnancy_ongoing", "later", "loss")
MSG_CHECK_IN = "MSG_CHECK_IN_NEUTRAL"
MSG_PARTNER_CHECK_IN = "MSG_PARTNER_CHECK_IN_NEUTRAL"
_ATTEMPT_EVENTS = ("check_in_triggered", "check_in_reminder_prepared")


@dataclass(frozen=True)
class CheckInConfig:
    """All three values must be supplied explicitly. There are deliberately NO defaults, because the
    threshold, cadence and stop policy are not approved yet (team decision, specification section 13)."""
    inactivity_threshold_days: int
    reminder_interval_days: int
    max_attempts: int

    def __post_init__(self):
        for name in ("inactivity_threshold_days", "reminder_interval_days", "max_attempts"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a whole number of at least 1")


# ----------------------------------------------------------------------------- helpers
def _no_action(reason):
    return {"action": "no_action", "reason": reason, "state_changed": False, "notifications": []}


def _ts(event):
    return datetime.fromisoformat(event["timestamp"])


def _open_check_in(store, user_id):
    """The unanswered check-in for this user, derived from the event log, or None."""
    rec = store.records.get(user_id)
    if rec is None or not rec.pending_check_in:
        return None
    triggered = [e for e in store.events if e["event_type"] == "check_in_triggered" and e["user_id"] == user_id]
    if not triggered:
        return None
    cid = triggered[-1]["check_in_id"]
    related = [e for e in store.events if e.get("check_in_id") == cid and e["user_id"] == user_id]
    attempts = sum(1 for e in related if e["event_type"] in _ATTEMPT_EVENTS)
    contacts = [_ts(e) for e in related if e["event_type"] in _ATTEMPT_EVENTS
                or (e["event_type"] == "check_in_response" and e["response"] == "later")]
    return {"check_in_id": cid, "attempts": attempts, "last_contact_at": max(contacts)}


def _notifications(store, user_id, include_partner):
    items = [{"recipient": "user", "message_id": MSG_CHECK_IN, "lock_screen_preview": "generic"}]
    if include_partner and pc.partner_may_receive(store, user_id, "inactivity_check_in_notification"):
        items.append({"recipient": "partner", "message_id": MSG_PARTNER_CHECK_IN, "lock_screen_preview": "generic"})
    return items


def _log(store, event_type, user_id, now, **fields):
    event = {"event_type": event_type, "event_id": lp._new_event_id(store), "user_id": user_id,
             "timestamp": now.isoformat(timespec="seconds")}
    event.update(fields)
    store.events.append(event)
    return event


# ----------------------------------------------------------------------------- operations
def evaluate_check_in(store, user_id, config, now=None):
    """Called periodically. Decides whether a check-in or reminder is due. NEVER changes the pregnancy status."""
    now = now or lp._now()
    rec = store.records.get(user_id)
    if rec is None:
        return _no_action("unknown_user")
    if rec.workflow_state != "active_pregnancy":
        return _no_action("not_in_active_pregnancy")

    open_ci = _open_check_in(store, user_id)
    if open_ci is None:
        stamps = [t for t in (rec.last_app_activity_at, rec.last_confirmed_status_at) if t is not None]
        if not stamps:
            return _no_action("no_activity_reference")
        if now - max(stamps) < timedelta(days=config.inactivity_threshold_days):
            return _no_action("threshold_not_reached")
        number = 1 + sum(1 for e in store.events if e["event_type"] == "check_in_triggered")
        cid = f"chk_{number:04d}"
        rec.pending_check_in = True
        _log(store, "check_in_triggered", user_id, now, check_in_id=cid, attempt=1)
        return {"action": "check_in_created", "state_changed": False, "workflow_state": rec.workflow_state,
                "check_in_id": cid, "notifications": _notifications(store, user_id, include_partner=True)}

    if open_ci["attempts"] >= config.max_attempts:
        return {"action": "reminders_exhausted", "reason": "max_attempts_reached", "state_changed": False,
                "check_in_id": open_ci["check_in_id"], "notifications": []}
    if now - open_ci["last_contact_at"] >= timedelta(days=config.reminder_interval_days):
        attempt = open_ci["attempts"] + 1
        _log(store, "check_in_reminder_prepared", user_id, now, check_in_id=open_ci["check_in_id"], attempt=attempt)
        return {"action": "reminder_due", "state_changed": False, "workflow_state": rec.workflow_state,
                "check_in_id": open_ci["check_in_id"], "attempt": attempt,
                "notifications": _notifications(store, user_id, include_partner=False)}   # partner: first notice only
    return _no_action("waiting_for_response_or_interval")


def respond_to_check_in(store, user_id, *, actor, response, now=None):
    """The user answers a check-in. Responses: 'pregnancy_ongoing', 'later', 'loss'.
    'loss' only starts the explicit confirmation flow and changes NO state."""
    now = now or lp._now()
    rec = store.records.get(user_id)
    if rec is None:
        return lp._rejected("unknown_user")
    if actor != "user":
        return lp._rejected("actor_not_authorized")
    if type(response) is not str or response not in RESPONSES:
        return lp._rejected("invalid_response")
    open_ci = _open_check_in(store, user_id)
    if open_ci is None:
        return lp._rejected("no_pending_check_in")

    rec.last_app_activity_at = now          # answering is app activity; it is never a loss signal
    _log(store, "check_in_response", user_id, now, check_in_id=open_ci["check_in_id"], response=response)
    base = {"status": "applied", "state_changed": False, "workflow_state": rec.workflow_state,
            "check_in_id": open_ci["check_in_id"]}
    if response == "pregnancy_ongoing":
        rec.pending_check_in = False
        rec.last_confirmed_status_at = now
        return {**base, "next_step": "none"}
    if response == "later":
        return {**base, "next_step": "reminder_policy_continues"}
    return {**base, "next_step": "explicit_loss_confirmation_required"}


def record_delivery_outcome(store, user_id, check_in_id, delivered, now=None):
    """Remember whether a check-in notification was delivered. A failure NEVER changes any state."""
    now = now or lp._now()
    open_ci = _open_check_in(store, user_id)
    if open_ci is None or open_ci["check_in_id"] != check_in_id:
        return lp._rejected("unknown_check_in")
    if type(delivered) is not bool:
        return lp._rejected("invalid_value")
    _log(store, "check_in_delivery_outcome", user_id, now, check_in_id=check_in_id, delivered=delivered)
    return {"status": "applied", "state_changed": False,
            "workflow_state": store.records[user_id].workflow_state}


def check_in_status(store, user_id):
    """Read-only summary for tests and demos."""
    rec = store.records.get(user_id)
    if rec is None:
        return None
    open_ci = _open_check_in(store, user_id)
    return {"workflow_state": rec.workflow_state, "pending": rec.pending_check_in,
            "check_in_id": open_ci["check_in_id"] if open_ci else None,
            "attempts": open_ci["attempts"] if open_ci else 0}
