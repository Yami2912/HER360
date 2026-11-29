"""
HER360 Fertility - Loss-Sensitive Protocol: core state machine (v0.1)

Deterministic, rule-based backend logic. NO machine learning. In-memory store only
(no database until the research phase is complete).

Safety rules enforced here
  - Only the USER can confirm a loss, with a real boolean True. A partner, the system, text such as 'yes',
    inactivity, a missed period, silence, non-response or any model output can never create a loss state.
  - A loss can only be confirmed from active_pregnancy.
  - After a confirmed loss: pregnancy-progress notifications pause, support becomes AVAILABLE (never forced),
    ovulation predictor / cycle tracking / fertility reminders pause, history is preserved, and nothing is
    shared with a partner unless the user explicitly authorised that specific category.
  - Reactivation is user-led and granular. The predictor also needs a CURRENT period date before it resumes.
  - The predictor only ever receives a generic 'paused' signal, never the reason.
  - Messages are returned as message IDs only. Final wording must come from reviewed copy.
  - Rejected requests change nothing and write nothing.
"""
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

IST = timezone(timedelta(hours=5, minutes=30))

# The 14 columns of loss_sensitive_user_event_template.csv, in order. Do not change without team approval.
AUDIT_COLUMNS = [
    "event_id", "user_id", "event_timestamp", "pregnancy_status_before", "loss_status_user_confirmed",
    "loss_date_optional", "support_preference_json", "notification_preference_json",
    "partner_sharing_preference_json", "reactivation_preference_json", "state_after",
    "reminders_paused_json", "support_resources_shown_json", "actor_confirmation",
]

WORKFLOW_STATES = ("fertility_features_active", "active_pregnancy", "loss_confirmed", "reactivation_pending")
PREGNANCY_NOTIFICATION_CATEGORIES = ("pregnancy_milestones", "fetal_development_updates",
                                     "pregnancy_progress_messages", "pregnancy_reminders")
FEATURES = ("ovulation_predictor", "cycle_tracking", "fertility_reminders")
# Consent categories from the team specification, section 7.1
PARTNER_CATEGORIES = ("pregnancy_status", "pregnancy_milestones", "pregnancy_updates", "pregnancy_loss_information",
                      "support_updates", "recovery_progress", "inactivity_check_in_notification")

# Stub catalogue: IDs and categories only. NO advice text is written here. Content, clinical review,
# localisation and ownership are for the team to assign (specification, section 6).
SUPPORT_CATALOGUE = [
    {"resource_id": "SUP-EMOTIONAL-001", "category": "emotional_support", "review_status": "pending_review"},
    {"resource_id": "SUP-INFO-001", "category": "general_information", "review_status": "pending_review"},
    {"resource_id": "SUP-RECOVERY-001", "category": "recovery_self_care", "review_status": "pending_review"},
    {"resource_id": "SUP-PROFESSIONAL-001", "category": "seeking_professional_support", "review_status": "pending_review"},
    {"resource_id": "SUP-DIRECTORY-001", "category": "support_services_directory", "review_status": "pending_review"},
    {"resource_id": "SUP-FOLLOWUP-001", "category": "optional_follow_up", "review_status": "pending_review"},
]
_CATALOGUE_IDS = {r["resource_id"] for r in SUPPORT_CATALOGUE}

# Message IDs only. The wording is NOT written here.
MSG_LOSS_ACKNOWLEDGED = "MSG_LOSS_ACKNOWLEDGED"
MSG_PREGNANCY_NOTIFICATIONS_PAUSED = "MSG_PREGNANCY_NOTIFICATIONS_PAUSED"
MSG_SUPPORT_AVAILABLE = "MSG_SUPPORT_AVAILABLE"
MSG_REACTIVATION_NEEDS_CYCLE_INFO = "MSG_REACTIVATION_NEEDS_CYCLE_INFO"
MSG_REACTIVATED = "MSG_REACTIVATED"


@dataclass
class UserRecord:
    user_id: str
    workflow_state: str = "fertility_features_active"
    pending_check_in: bool = False
    last_app_activity_at: Optional[datetime] = None
    last_confirmed_status_at: Optional[datetime] = None
    loss_date: Optional[date] = None
    loss_confirmed_at: Optional[datetime] = None
    notifications_paused: List[str] = field(default_factory=list)
    features: Dict[str, bool] = field(default_factory=lambda: {f: True for f in FEATURES})
    support_pathway_available: bool = False
    dismissed_resources: List[str] = field(default_factory=list)
    follow_up_notifications: bool = False
    partner_sharing: Dict[str, bool] = field(default_factory=lambda: {c: False for c in PARTNER_CATEGORIES})
    history: List[Dict[str, Any]] = field(default_factory=list)   # never deleted


class ProtocolStore:
    """In-memory only. Holds user records, 14-column audit rows, and a separate extended event log."""
    def __init__(self):
        self.records: Dict[str, UserRecord] = {}
        self.audit_rows: List[Dict[str, Any]] = []     # exactly the 14 template columns
        self.events: List[Dict[str, Any]] = []         # PROPOSED extended log (not the 14 columns): needs team approval
        self.seen_event_ids = set()


# ----------------------------------------------------------------------------- helpers
def _now():
    return datetime.now(IST)


def _rejected(reason):
    return {"status": "rejected", "reason": reason, "state_changed": False}


def _duplicate(rec):
    return {"status": "duplicate_ignored", "state_changed": False, "workflow_state": rec.workflow_state}


def _json(obj):
    return json.dumps(obj, sort_keys=True)


def _new_event_id(store):
    return f"evt_{len(store.audit_rows) + len(store.events) + 1:06d}"


def _available_resources(rec):
    return [dict(r) for r in SUPPORT_CATALOGUE if r["resource_id"] not in rec.dismissed_resources]


def _write_audit(store, rec, *, event_id, now, before, after, loss_confirmed, loss_date=None, support_pref=None,
                 notif_pref=None, partner_pref=None, reactivation_pref=None, shown=None, actor_confirmation):
    row = {
        "event_id": event_id,
        "user_id": rec.user_id,
        "event_timestamp": now.isoformat(timespec="seconds"),
        "pregnancy_status_before": before,
        "loss_status_user_confirmed": bool(loss_confirmed),
        "loss_date_optional": loss_date.isoformat() if loss_date else "",
        "support_preference_json": _json(support_pref or {}),
        "notification_preference_json": _json(notif_pref or {}),
        "partner_sharing_preference_json": _json(partner_pref or {}),
        "reactivation_preference_json": _json(reactivation_pref or {}),
        "state_after": after,
        "reminders_paused_json": _json(sorted(rec.notifications_paused)),
        "support_resources_shown_json": _json(sorted(shown or [])),
        "actor_confirmation": actor_confirmation,
    }
    if list(row) != AUDIT_COLUMNS:
        raise RuntimeError("audit row does not match the approved 14-column template")
    store.audit_rows.append(row)
    store.seen_event_ids.add(event_id)
    return row


def _validate_partner_pref(pref):
    if pref is None:
        return {}, None
    if not isinstance(pref, dict):
        return None, "invalid_partner_preference"
    for k, v in pref.items():
        if k not in PARTNER_CATEGORIES or type(v) is not bool:
            return None, "invalid_partner_preference"
    return dict(pref), None


def _validate_support_pref(pref):
    if pref is None:
        return {}, None
    if not isinstance(pref, dict) or set(pref) - {"follow_up_notifications"}:
        return None, "invalid_support_preference"
    if "follow_up_notifications" in pref and type(pref["follow_up_notifications"]) is not bool:
        return None, "invalid_support_preference"
    return dict(pref), None


def _cycle_date_ok(rec, d, now):
    """A current period date must be a real date, not in the future, and AFTER the loss."""
    if type(d) is not date or d > now.date():
        return False
    ref = rec.loss_date or (rec.loss_confirmed_at.date() if rec.loss_confirmed_at else None)
    return ref is None or d > ref


# ----------------------------------------------------------------------------- operations
def register_pregnancy(store, user_id, *, actor, confirmation, now=None, event_id=None):
    """The user registers an active pregnancy. Only the user can do this."""
    now = now or _now()
    if actor != "user":
        return _rejected("actor_not_authorized")
    if type(confirmation) is not bool:
        return _rejected("invalid_confirmation")
    if confirmation is not True:
        return _rejected("not_confirmed")
    if event_id is not None and event_id in store.seen_event_ids:
        rec = store.records.get(user_id)
        return _duplicate(rec) if rec else _rejected("unknown_user")
    rec = store.records.get(user_id)
    if rec is not None and rec.workflow_state == "active_pregnancy":
        return _duplicate(rec)
    if rec is not None and rec.workflow_state != "fertility_features_active":
        return _rejected("transition_not_allowed")
    if rec is None:
        rec = UserRecord(user_id=user_id)
        store.records[user_id] = rec
    event_id = event_id or _new_event_id(store)
    before = rec.workflow_state
    rec.workflow_state = "active_pregnancy"
    rec.pending_check_in = False
    rec.last_confirmed_status_at = now
    rec.history.append({"registered_at": now.isoformat(timespec="seconds"), "outcome": None, "loss_date": None})
    store.events.append({"event_type": "pregnancy_registered", "event_id": event_id, "user_id": user_id,
                         "timestamp": now.isoformat(timespec="seconds"), "state_before": before,
                         "state_after": "active_pregnancy"})
    store.seen_event_ids.add(event_id)
    return {"status": "applied", "state_changed": True, "workflow_state": "active_pregnancy",
            "predictor_signal": "paused", "audit_event_id": event_id}


def record_activity(store, user_id, now=None):
    """Remember when the user was last active in the app. This is NOT a pregnancy-status confirmation."""
    rec = store.records.get(user_id)
    if rec is None:
        return _rejected("unknown_user")
    rec.last_app_activity_at = now or _now()
    return {"status": "applied", "state_changed": False}


def confirm_loss(store, user_id, *, confirmation, actor, now=None, loss_date=None, event_id=None,
                 support_preference=None, partner_sharing_preference=None):
    """Only transition into loss_confirmed. Requires actor == 'user' and confirmation is the boolean True."""
    now = now or _now()
    rec = store.records.get(user_id)
    if rec is None:
        return _rejected("unknown_user")
    if actor != "user":
        return _rejected("actor_not_authorized")
    if type(confirmation) is not bool:
        return _rejected("invalid_confirmation")
    if confirmation is not True:
        return _rejected("not_confirmed")
    if event_id is not None and event_id in store.seen_event_ids:
        return _duplicate(rec)
    if rec.workflow_state == "loss_confirmed":
        return _duplicate(rec)
    if rec.workflow_state != "active_pregnancy":
        return _rejected("transition_not_allowed")
    if loss_date is not None and (type(loss_date) is not date or loss_date > now.date()):
        return _rejected("invalid_loss_date")
    partner_pref, err = _validate_partner_pref(partner_sharing_preference)
    if err:
        return _rejected(err)
    support_pref, err = _validate_support_pref(support_preference)
    if err:
        return _rejected(err)

    # everything valid: apply (nothing above changed any state)
    event_id = event_id or _new_event_id(store)
    before = rec.workflow_state
    rec.workflow_state = "loss_confirmed"
    rec.pending_check_in = False
    rec.loss_date, rec.loss_confirmed_at, rec.last_confirmed_status_at = loss_date, now, now
    rec.notifications_paused = sorted(set(rec.notifications_paused) | set(PREGNANCY_NOTIFICATION_CATEGORIES))
    for f in FEATURES:
        rec.features[f] = False
    rec.support_pathway_available = True
    if "follow_up_notifications" in support_pref:
        rec.follow_up_notifications = support_pref["follow_up_notifications"]
    for k, v in partner_pref.items():
        rec.partner_sharing[k] = v
    if rec.history:
        rec.history[-1]["outcome"] = "loss_confirmed"
        rec.history[-1]["loss_date"] = loss_date.isoformat() if loss_date else None

    # partner effects are INSTRUCTIONS only, and only for what the user explicitly authorised
    partner_effects = ([{"action": "share_category", "category": "pregnancy_loss_information"}]
                       if rec.partner_sharing["pregnancy_loss_information"] else [])
    resources = _available_resources(rec)
    _write_audit(store, rec, event_id=event_id, now=now, before=before, after="loss_confirmed", loss_confirmed=True,
                 loss_date=loss_date, support_pref=support_pref,
                 notif_pref={"pregnancy_categories_paused": list(PREGNANCY_NOTIFICATION_CATEGORIES)},
                 partner_pref=partner_pref, shown=[r["resource_id"] for r in resources],
                 actor_confirmation="user_explicit_confirmation")
    return {"status": "applied", "state_changed": True, "workflow_state": "loss_confirmed",
            "notifications_paused": list(rec.notifications_paused),
            "support_pathway": {"available": True, "resources": resources},
            "partner_effects": partner_effects, "predictor_signal": "paused",
            "message_ids": [MSG_LOSS_ACKNOWLEDGED, MSG_PREGNANCY_NOTIFICATIONS_PAUSED, MSG_SUPPORT_AVAILABLE],
            "audit_event_id": event_id}


def infer_loss_from_signal(store, user_id, signal):
    """Inactivity, missed period, silence, non-response, partner statement or model output: ALWAYS rejected."""
    return {"status": "rejected", "reason": "inference_not_allowed", "state_changed": False,
            "signal": signal if isinstance(signal, str) else "unknown"}


def choose_support(store, user_id, *, actor, open_resource_ids=(), dismiss_resource_ids=(),
                   follow_up_notifications=None, now=None, event_id=None):
    """The user opens or dismisses individual resources. Support stays available; nothing is forced."""
    now = now or _now()
    rec = store.records.get(user_id)
    if rec is None:
        return _rejected("unknown_user")
    if actor != "user":
        return _rejected("actor_not_authorized")
    if not rec.support_pathway_available:
        return _rejected("support_not_available")
    opened, dismissed = list(open_resource_ids), list(dismiss_resource_ids)
    if not set(opened) | set(dismissed) <= _CATALOGUE_IDS:
        return _rejected("unknown_resource")
    if set(opened) & set(dismissed):
        return _rejected("conflicting_choice")
    if follow_up_notifications is not None and type(follow_up_notifications) is not bool:
        return _rejected("invalid_support_preference")
    if event_id is not None and event_id in store.seen_event_ids:
        return _duplicate(rec)

    event_id = event_id or _new_event_id(store)
    rec.dismissed_resources = sorted((set(rec.dismissed_resources) | set(dismissed)) - set(opened))
    if follow_up_notifications is not None:
        rec.follow_up_notifications = follow_up_notifications
    _write_audit(store, rec, event_id=event_id, now=now, before=rec.workflow_state, after=rec.workflow_state,
                 loss_confirmed=True, support_pref={"follow_up_notifications": rec.follow_up_notifications,
                                                    "dismissed": rec.dismissed_resources},
                 shown=opened, actor_confirmation="user_choice")
    return {"status": "applied", "state_changed": False, "support_pathway": {
        "available": True, "resources": _available_resources(rec)}, "audit_event_id": event_id}


def reactivate(store, user_id, *, actor, approved_features, resume_notifications=(), current_last_period_date=None,
               now=None, event_id=None):
    """User-led, granular reactivation. Only what the user approves resumes; everything else stays paused."""
    now = now or _now()
    rec = store.records.get(user_id)
    if rec is None:
        return _rejected("unknown_user")
    if actor != "user":
        return _rejected("actor_not_authorized")
    if rec.workflow_state not in ("loss_confirmed", "reactivation_pending"):
        return _rejected("transition_not_allowed")
    approved, resume = list(approved_features), list(resume_notifications)
    if not approved:
        return _rejected("no_feature_selected")
    if not set(approved) <= set(FEATURES) or not set(resume) <= set(PREGNANCY_NOTIFICATION_CATEGORIES):
        return _rejected("unknown_setting")
    if current_last_period_date is not None and not _cycle_date_ok(rec, current_last_period_date, now):
        return _rejected("stale_or_invalid_cycle_date")
    if event_id is not None and event_id in store.seen_event_ids:
        return _duplicate(rec)

    event_id = event_id or _new_event_id(store)
    before = rec.workflow_state
    for f in approved:
        rec.features[f] = True
    rec.notifications_paused = sorted(set(rec.notifications_paused) - set(resume))
    predictor_needs_info = rec.features["ovulation_predictor"] and current_last_period_date is None
    rec.workflow_state = "reactivation_pending" if predictor_needs_info else "fertility_features_active"
    _write_audit(store, rec, event_id=event_id, now=now, before=before, after=rec.workflow_state, loss_confirmed=True,
                 loss_date=rec.loss_date,
                 reactivation_pref={"features": sorted(approved), "notifications_resumed": sorted(resume),
                                    "current_cycle_info_provided": current_last_period_date is not None},
                 actor_confirmation="user_explicit_request")
    return {"status": "applied", "state_changed": True, "workflow_state": rec.workflow_state,
            "predictor_signal": "paused" if rec.workflow_state != "fertility_features_active" else "cycle_tracking",
            "still_paused": {"features": sorted(f for f in FEATURES if not rec.features[f]),
                             "notifications": list(rec.notifications_paused)},
            "message_ids": [MSG_REACTIVATION_NEEDS_CYCLE_INFO] if predictor_needs_info else [MSG_REACTIVATED],
            "audit_event_id": event_id}


def provide_current_cycle_info(store, user_id, *, actor, last_period_date, now=None, event_id=None):
    """Completes a pending reactivation: the predictor resumes only with a CURRENT period date (after the loss)."""
    now = now or _now()
    rec = store.records.get(user_id)
    if rec is None:
        return _rejected("unknown_user")
    if actor != "user":
        return _rejected("actor_not_authorized")
    if rec.workflow_state != "reactivation_pending":
        return _rejected("transition_not_allowed")
    if not _cycle_date_ok(rec, last_period_date, now):
        return _rejected("stale_or_invalid_cycle_date")
    event_id = event_id or _new_event_id(store)
    before = rec.workflow_state
    rec.workflow_state = "fertility_features_active"
    _write_audit(store, rec, event_id=event_id, now=now, before=before, after="fertility_features_active",
                 loss_confirmed=True, loss_date=rec.loss_date,
                 reactivation_pref={"current_cycle_info_provided": True}, actor_confirmation="user_provided_cycle_info")
    return {"status": "applied", "state_changed": True, "workflow_state": "fertility_features_active",
            "predictor_signal": "cycle_tracking", "message_ids": [MSG_REACTIVATED], "audit_event_id": event_id}


def predictor_gate(store, user_id):
    """What to pass to the Ovulation Predictor as reproductive_state. Only 'paused' or 'cycle_tracking':
    the reason is never included."""
    rec = store.records.get(user_id)
    if rec is None:
        return {"reproductive_state_for_predictor": "cycle_tracking", "needs_current_cycle_info": False}
    paused = rec.workflow_state != "fertility_features_active" or not rec.features["ovulation_predictor"]
    return {"reproductive_state_for_predictor": "paused" if paused else "cycle_tracking",
            "needs_current_cycle_info": rec.workflow_state == "reactivation_pending"}


def snapshot(store, user_id):
    """Safe, read-only summary for tests and demos."""
    rec = store.records.get(user_id)
    if rec is None:
        return None
    return {"workflow_state": rec.workflow_state, "pending_check_in": rec.pending_check_in,
            "notifications_paused": list(rec.notifications_paused), "features": dict(rec.features),
            "support_pathway_available": rec.support_pathway_available,
            "dismissed_resources": list(rec.dismissed_resources),
            "partner_sharing": dict(rec.partner_sharing), "history": [dict(h) for h in rec.history]}
