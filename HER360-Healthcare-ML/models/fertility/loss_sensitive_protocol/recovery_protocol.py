from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent if "__file__" in globals() else pathlib.Path.cwd()
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    from . import loss_protocol as lp
except ImportError:
    import loss_protocol as lp

IST = timezone(timedelta(hours=5, minutes=30))

RESOURCE_METADATA: Dict[str, Dict[str, Any]] = {
    "SUP-EMOTIONAL-001": {
        "resource_id": "SUP-EMOTIONAL-001",
        "category": "emotional_support",
        "audience": "user_post_loss",
        "language": "en",
        "clinical_reviewer_status": "pending_review",
        "last_reviewed_date": None,
        "source": "curated_internal",
        "recovery_context": "early_emotional_care",
        "requires_professional_referral": False,
    },
    "SUP-INFO-001": {
        "resource_id": "SUP-INFO-001",
        "category": "general_information",
        "audience": "user_post_loss",
        "language": "en",
        "clinical_reviewer_status": "pending_review",
        "last_reviewed_date": None,
        "source": "curated_internal",
        "recovery_context": "understanding_loss",
        "requires_professional_referral": False,
    },
    "SUP-RECOVERY-001": {
        "resource_id": "SUP-RECOVERY-001",
        "category": "recovery_self_care",
        "audience": "user_post_loss",
        "language": "en",
        "clinical_reviewer_status": "pending_review",
        "last_reviewed_date": None,
        "source": "curated_internal",
        "recovery_context": "physical_and_daily_recovery",
        "requires_professional_referral": False,
    },
    "SUP-PROFESSIONAL-001": {
        "resource_id": "SUP-PROFESSIONAL-001",
        "category": "seeking_professional_support",
        "audience": "user_post_loss",
        "language": "en",
        "clinical_reviewer_status": "pending_review",
        "last_reviewed_date": None,
        "source": "curated_internal",
        "recovery_context": "clinical_escalation",
        "requires_professional_referral": True,
    },
    "SUP-DIRECTORY-001": {
        "resource_id": "SUP-DIRECTORY-001",
        "category": "support_services_directory",
        "audience": "user_post_loss",
        "language": "en",
        "clinical_reviewer_status": "pending_review",
        "last_reviewed_date": None,
        "source": "curated_internal",
        "recovery_context": "local_and_helpline_access",
        "requires_professional_referral": False,
    },
    "SUP-FOLLOWUP-001": {
        "resource_id": "SUP-FOLLOWUP-001",
        "category": "optional_follow_up",
        "audience": "user_post_loss",
        "language": "en",
        "clinical_reviewer_status": "pending_review",
        "last_reviewed_date": None,
        "source": "curated_internal",
        "recovery_context": "longitudinal_checkin",
        "requires_professional_referral": False,
    },
}

VALID_SUPPORT_PREFS = (
    "emotional_support",
    "practical_recovery",
    "medical_information",
    "no_immediate_engagement",
)
VALID_CHECKIN_FREQUENCIES = ("none", "weekly", "biweekly", "monthly")


@dataclass
class RecoverySupportProfile:
    user_id: str
    support_preference: List[str] = field(default_factory=list)
    recovery_support_enabled: bool = False
    preferred_checkin_frequency: str = "none"
    professional_support_requested: bool = False
    notification_preference: Dict[str, bool] = field(default_factory=dict)
    reactivation_preference: Dict[str, bool] = field(
        default_factory=lambda: {f: False for f in lp.FEATURES}
    )


@dataclass
class CheckInConfig:
    inactivity_threshold_days: int = 14
    max_reminders: int = 2
    channel: str = "in_app"
    opted_out: bool = False
    snoozed_until: Optional[datetime] = None


@dataclass
class CheckInRecord:
    checkin_id: str
    user_id: str
    created_at: datetime
    channel: str
    delivery_status: str = "queued"
    user_response: Optional[str] = None


@dataclass
class QueuedNotification:
    notification_id: str
    user_id: str
    category: str
    recipient: str
    status: str = "queued"
    suppression_reason: Optional[str] = None


class RecoveryStore:
    def __init__(self):
        self.profiles: Dict[str, RecoverySupportProfile] = {}
        self.checkin_configs: Dict[str, CheckInConfig] = {}
        self.checkins: List[CheckInRecord] = []
        self.notifications: Dict[str, QueuedNotification] = {}

    def get_or_create_profile(self, user_id: str) -> RecoverySupportProfile:
        return self.profiles.setdefault(user_id, RecoverySupportProfile(user_id=user_id))

    def get_or_create_checkin_config(self, user_id: str) -> CheckInConfig:
        return self.checkin_configs.setdefault(user_id, CheckInConfig())


def update_recovery_profile(
    rstore: RecoveryStore,
    pstore: lp.ProtocolStore,
    user_id: str,
    *,
    actor: str,
    support_preference: Optional[List[str]] = None,
    recovery_support_enabled: Optional[bool] = None,
    preferred_checkin_frequency: Optional[str] = None,
    professional_support_requested: Optional[bool] = None,
    notification_preference: Optional[Dict[str, bool]] = None,
    reactivation_preference: Optional[Dict[str, bool]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    if user_id not in pstore.records:
        return {"status": "rejected", "reason": "unknown_user", "state_changed": False}
    if actor != "user":
        return {"status": "rejected", "reason": "actor_not_authorized", "state_changed": False}
    if support_preference is not None and not set(support_preference).issubset(VALID_SUPPORT_PREFS):
        return {"status": "rejected", "reason": "invalid_support_preference", "state_changed": False}
    if preferred_checkin_frequency is not None and preferred_checkin_frequency not in VALID_CHECKIN_FREQUENCIES:
        return {"status": "rejected", "reason": "invalid_checkin_frequency", "state_changed": False}
    if reactivation_preference is not None and not set(reactivation_preference).issubset(set(lp.FEATURES)):
        return {"status": "rejected", "reason": "unknown_setting", "state_changed": False}

    profile = rstore.get_or_create_profile(user_id)
    if support_preference is not None:
        profile.support_preference = list(support_preference)
    if recovery_support_enabled is not None:
        profile.recovery_support_enabled = bool(recovery_support_enabled)
    if preferred_checkin_frequency is not None:
        profile.preferred_checkin_frequency = preferred_checkin_frequency
    if professional_support_requested is not None:
        profile.professional_support_requested = bool(professional_support_requested)
    if notification_preference is not None:
        profile.notification_preference.update(notification_preference)
    if reactivation_preference is not None:
        profile.reactivation_preference.update(reactivation_preference)

    pstore.events.append({
        "event_type": "recovery_profile_updated",
        "user_id": user_id,
        "timestamp": (now or datetime.now(IST)).isoformat(timespec="seconds"),
        "workflow_state_unchanged": pstore.records[user_id].workflow_state,
    })
    return {
        "status": "applied",
        "state_changed": False,
        "workflow_state": pstore.records[user_id].workflow_state,
        "profile": profile,
    }


def get_enriched_resources(
    pstore: lp.ProtocolStore,
    user_id: str,
    *,
    category: Optional[str] = None,
    language: str = "en",
) -> Dict[str, Any]:
    rec = pstore.records.get(user_id)
    if rec is None:
        return {"status": "rejected", "reason": "unknown_user", "resources": []}
    if not rec.support_pathway_available:
        return {"status": "rejected", "reason": "support_not_available", "resources": []}
    items = [
        dict(meta)
        for rid, meta in RESOURCE_METADATA.items()
        if rid not in rec.dismissed_resources
        and (category is None or meta["category"] == category)
        and meta["language"] == language
    ]
    return {"status": "ok", "resources": items}


def evaluate_inactivity_checkin(
    rstore: RecoveryStore,
    pstore: lp.ProtocolStore,
    user_id: str,
    *,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    rec = pstore.records.get(user_id)
    if rec is None:
        return {"status": "rejected", "reason": "unknown_user", "state_changed": False}
    now = now or datetime.now(IST)
    cfg = rstore.get_or_create_checkin_config(user_id)
    if rec.workflow_state != "active_pregnancy":
        return {"status": "not_due", "reason": "not_active_pregnancy", "state_changed": False}
    if cfg.opted_out:
        return {"status": "not_due", "reason": "opted_out", "state_changed": False}
    if cfg.snoozed_until and now < cfg.snoozed_until:
        return {"status": "not_due", "reason": "snoozed", "state_changed": False}
    ref_time = rec.last_app_activity_at or rec.last_confirmed_status_at
    if ref_time is None:
        return {"status": "not_due", "reason": "no_activity_baseline", "state_changed": False}
    if (now - ref_time) < timedelta(days=cfg.inactivity_threshold_days):
        return {"status": "not_due", "reason": "threshold_not_reached", "state_changed": False}
    if sum(1 for c in rstore.checkins if c.user_id == user_id) >= cfg.max_reminders:
        return {"status": "not_due", "reason": "max_reminders_reached", "state_changed": False}

    cid = f"chk_{len(rstore.checkins) + 1:05d}"
    rstore.checkins.append(CheckInRecord(cid, user_id, now, cfg.channel, "queued"))
    rec.pending_check_in = True
    pstore.events.append({
        "event_type": "inactivity_checkin_created",
        "event_id": cid,
        "user_id": user_id,
        "timestamp": now.isoformat(timespec="seconds"),
        "workflow_state": rec.workflow_state,
    })
    return {
        "status": "checkin_created",
        "checkin_id": cid,
        "state_changed": False,
        "workflow_state": rec.workflow_state,
        "message_id": "MSG_NEUTRAL_STATUS_CHECKIN",
    }


def dispatch_queued_notification(
    rstore: RecoveryStore,
    pstore: lp.ProtocolStore,
    notification_id: str,
) -> Dict[str, Any]:
    notif = rstore.notifications.get(notification_id)
    if notif is None:
        return {"status": "rejected", "reason": "unknown_notification"}
    if notif.status in ("delivered", "suppressed"):
        return {"status": "duplicate_ignored", "delivery_status": notif.status}
    rec = pstore.records.get(notif.user_id)
    if rec is None:
        notif.status, notif.suppression_reason = "suppressed", "unknown_user"
        return {"status": "suppressed", "reason": "unknown_user"}
    if notif.category in rec.notifications_paused:
        notif.status, notif.suppression_reason = "suppressed", "category_paused"
        return {"status": "suppressed", "reason": "category_paused"}
    if notif.recipient == "partner" and not rec.partner_sharing.get(notif.category, False):
        notif.status, notif.suppression_reason = "suppressed", "partner_permission_revoked_or_missing"
        return {"status": "suppressed", "reason": "partner_permission_revoked_or_missing"}
    notif.status = "delivered"
    return {"status": "delivered", "notification_id": notif.notification_id}
