import sys, pathlib, json
from datetime import datetime, timedelta, timezone
import pytest

ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "models" / "fertility").exists())
sys.path.insert(0, str(ROOT / "models" / "fertility" / "loss_sensitive_protocol"))
import loss_protocol as lp
import partner_consent as pc
import check_in as ci

IST = timezone(timedelta(hours=5, minutes=30))
T0 = datetime(2026, 10, 1, 9, 0, tzinfo=IST)
# TEST VALUES ONLY - NOT APPROVED. The real threshold, cadence and stop policy are a team decision.
CFG = ci.CheckInConfig(inactivity_threshold_days=14, reminder_interval_days=3, max_attempts=3)
SENSITIVE_WORDS = ["loss", "pregnan", "miscarriage", "postpartum"]


def days(n):
    return T0 + timedelta(days=n)


def pregnant(user="u1"):
    s = lp.ProtocolStore()
    assert lp.register_pregnancy(s, user, actor="user", confirmation=True, now=T0)["status"] == "applied"
    lp.record_activity(s, user, now=T0)
    return s


def with_check_in(user="u1"):
    s = pregnant(user)
    r = ci.evaluate_check_in(s, user, CFG, now=days(14))
    assert r["action"] == "check_in_created"
    return s, r


def no_sensitive_words(obj):
    text = json.dumps(obj).lower()
    return not any(w in text for w in SENSITIVE_WORDS)


# ---------------------------------------------------------------- configuration
def test_config_has_no_defaults_and_validates():
    with pytest.raises(TypeError):
        ci.CheckInConfig()
    for bad in [0, -1, 1.5, "7", None, True]:
        with pytest.raises(ValueError):
            ci.CheckInConfig(inactivity_threshold_days=bad, reminder_interval_days=3, max_attempts=3)
    with pytest.raises(ValueError):
        ci.CheckInConfig(inactivity_threshold_days=14, reminder_interval_days=0, max_attempts=3)
    with pytest.raises(ValueError):
        ci.CheckInConfig(inactivity_threshold_days=14, reminder_interval_days=3, max_attempts=0)


def test_config_is_immutable():
    with pytest.raises(Exception):
        CFG.max_attempts = 99


# ---------------------------------------------------------------- inactivity creates a check-in, never a status change
def test_threshold_reached_creates_check_in_without_changing_status():
    s = pregnant()
    confirmed_before = s.records["u1"].last_confirmed_status_at
    r = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    assert r["action"] == "check_in_created" and r["state_changed"] is False
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"
    assert s.records["u1"].pending_check_in is True
    assert s.records["u1"].last_confirmed_status_at == confirmed_before
    assert r["check_in_id"] == "chk_0001"


def test_threshold_not_reached_does_nothing():
    s = pregnant()
    r = ci.evaluate_check_in(s, "u1", CFG, now=days(13))
    assert r["action"] == "no_action" and r["reason"] == "threshold_not_reached" and r["notifications"] == []
    assert s.records["u1"].pending_check_in is False


def test_check_ins_only_for_active_pregnancy():
    s = lp.ProtocolStore()
    s.records["u2"] = lp.UserRecord(user_id="u2", last_app_activity_at=T0)
    assert ci.evaluate_check_in(s, "u2", CFG, now=days(100))["reason"] == "not_in_active_pregnancy"
    assert ci.evaluate_check_in(s, "ghost", CFG, now=days(100))["reason"] == "unknown_user"
    lost = pregnant("u3")
    lp.confirm_loss(lost, "u3", confirmation=True, actor="user", now=days(1))
    assert ci.evaluate_check_in(lost, "u3", CFG, now=days(100))["reason"] == "not_in_active_pregnancy"


def test_no_activity_reference_means_no_check_in():
    s = lp.ProtocolStore()
    s.records["u1"] = lp.UserRecord(user_id="u1", workflow_state="active_pregnancy")
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(100))["reason"] == "no_activity_reference"


def test_evaluating_twice_does_not_create_two_check_ins():
    s, _ = with_check_in()
    again = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    assert again["action"] == "no_action"
    assert sum(1 for e in s.events if e["event_type"] == "check_in_triggered") == 1


def test_activity_does_not_clear_a_pending_check_in():
    s, _ = with_check_in()
    lp.record_activity(s, "u1", now=days(15))
    assert s.records["u1"].pending_check_in is True


def test_check_ins_never_write_14_column_audit_rows_and_never_infer_loss():
    s, _ = with_check_in()
    ci.evaluate_check_in(s, "u1", CFG, now=days(20))
    assert s.audit_rows == []
    assert lp.infer_loss_from_signal(s, "u1", "inactivity")["reason"] == "inference_not_allowed"
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"


# ---------------------------------------------------------------- no response: reminder policy, then stop
def test_no_response_follows_reminder_policy_then_stops():
    s, _ = with_check_in()
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(16))["action"] == "no_action"        # interval not elapsed
    r2 = ci.evaluate_check_in(s, "u1", CFG, now=days(17))
    assert r2["action"] == "reminder_due" and r2["attempt"] == 2
    r3 = ci.evaluate_check_in(s, "u1", CFG, now=days(20))
    assert r3["action"] == "reminder_due" and r3["attempt"] == 3
    r4 = ci.evaluate_check_in(s, "u1", CFG, now=days(60))
    assert r4["action"] == "reminders_exhausted" and r4["notifications"] == []
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(400))["action"] == "reminders_exhausted"
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"                       # never inferred
    assert s.records["u1"].pending_check_in is True                                           # still unconfirmed
    assert ci.check_in_status(s, "u1")["attempts"] == 3


def test_reminders_do_not_notify_the_partner_again():
    s = pregnant()
    pc.set_partner_permission(s, "u1", actor="user", category="inactivity_check_in_notification", granted=True, now=T0)
    first = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    reminder = ci.evaluate_check_in(s, "u1", CFG, now=days(17))
    assert {n["recipient"] for n in first["notifications"]} == {"user", "partner"}
    assert {n["recipient"] for n in reminder["notifications"]} == {"user"}


# ---------------------------------------------------------------- user responses
def test_user_confirms_pregnancy_ongoing():
    s, _ = with_check_in()
    r = ci.respond_to_check_in(s, "u1", actor="user", response="pregnancy_ongoing", now=days(15))
    assert r["status"] == "applied" and r["next_step"] == "none" and r["state_changed"] is False
    rec = s.records["u1"]
    assert rec.pending_check_in is False and rec.last_confirmed_status_at == days(15)
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"
    # answering counts as activity, so no immediate new check-in
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(16))["action"] == "no_action"
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(29))["action"] == "check_in_created"


def test_later_keeps_the_check_in_open_and_restarts_the_interval_without_inferring_anything():
    s, _ = with_check_in()
    r = ci.respond_to_check_in(s, "u1", actor="user", response="later", now=days(15))
    assert r["next_step"] == "reminder_policy_continues"
    assert s.records["u1"].pending_check_in is True
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(17))["action"] == "no_action"         # interval restarted at day 15
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(18))["action"] == "reminder_due"


def test_loss_response_only_starts_the_explicit_flow_and_changes_no_state():
    s, _ = with_check_in()
    r = ci.respond_to_check_in(s, "u1", actor="user", response="loss", now=days(15))
    assert r["next_step"] == "explicit_loss_confirmation_required" and r["state_changed"] is False
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy" and s.audit_rows == []


def test_explicit_confirmation_after_the_loss_response_completes_the_flow():
    s, _ = with_check_in()
    ci.respond_to_check_in(s, "u1", actor="user", response="loss", now=days(15))
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=days(15))
    assert r["status"] == "applied" and len(s.audit_rows) == 1
    assert s.records["u1"].pending_check_in is False
    assert ci.evaluate_check_in(s, "u1", CFG, now=days(100))["reason"] == "not_in_active_pregnancy"


@pytest.mark.parametrize("actor", ["partner", "system", "admin", None, ""])
def test_only_the_user_can_answer_a_check_in(actor):
    s, _ = with_check_in()
    r = ci.respond_to_check_in(s, "u1", actor=actor, response="pregnancy_ongoing", now=days(15))
    assert r["reason"] == "actor_not_authorized" and s.records["u1"].pending_check_in is True


@pytest.mark.parametrize("bad", ["yes", "Loss", "LOSS", "ongoing", "", None, 1, True, ["loss"]])
def test_invalid_responses_are_rejected_and_change_nothing(bad):
    s, _ = with_check_in()
    r = ci.respond_to_check_in(s, "u1", actor="user", response=bad, now=days(15))
    assert r["reason"] == "invalid_response" and s.records["u1"].pending_check_in is True


def test_responding_without_a_pending_check_in_is_rejected():
    s = pregnant()
    assert ci.respond_to_check_in(s, "u1", actor="user", response="pregnancy_ongoing")["reason"] == "no_pending_check_in"
    assert ci.respond_to_check_in(s, "ghost", actor="user", response="later")["reason"] == "unknown_user"


# ---------------------------------------------------------------- notification safety
def test_notifications_are_neutral_ids_with_generic_previews():
    s = pregnant()
    pc.set_partner_permission(s, "u1", actor="user", category="inactivity_check_in_notification", granted=True, now=T0)
    r = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    for n in r["notifications"]:
        assert set(n) == {"recipient", "message_id", "lock_screen_preview"}
        assert n["lock_screen_preview"] == "generic" and n["message_id"].startswith("MSG_")
    assert no_sensitive_words(r["notifications"])


# ---------------------------------------------------------------- partner permission and check-ins
def test_no_partner_notification_without_specific_permission():
    s = pregnant()
    r = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    assert [n["recipient"] for n in r["notifications"]] == ["user"]


def test_other_permissions_do_not_allow_partner_check_ins():
    s = pregnant()
    for cat in ["pregnancy_status", "pregnancy_milestones", "pregnancy_updates", "support_updates"]:
        pc.set_partner_permission(s, "u1", actor="user", category=cat, granted=True, now=T0)
    r = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    assert [n["recipient"] for n in r["notifications"]] == ["user"]


def test_partner_notification_is_neutral_and_only_with_permission():
    s = pregnant()
    pc.set_partner_permission(s, "u1", actor="user", category="inactivity_check_in_notification", granted=True, now=T0)
    r = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    partner = [n for n in r["notifications"] if n["recipient"] == "partner"]
    assert len(partner) == 1 and partner[0]["message_id"] == ci.MSG_PARTNER_CHECK_IN
    assert no_sensitive_words(partner)


def test_revoking_permission_stops_future_partner_check_ins():
    s = pregnant()
    pc.set_partner_permission(s, "u1", actor="user", category="inactivity_check_in_notification", granted=True, now=T0)
    out = pc.set_partner_permission(s, "u1", actor="user", category="inactivity_check_in_notification",
                                    granted=False, now=days(1))
    assert out["status"] == "applied" and out["message_ids"] == [pc.MSG_REVOCATION_APPLIES_TO_FUTURE_SHARING]
    assert pc.partner_may_receive(s, "u1", "inactivity_check_in_notification") is False
    r = ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    assert [n["recipient"] for n in r["notifications"]] == ["user"]


# ---------------------------------------------------------------- partner consent functions
def test_permissions_default_to_off_for_every_category():
    s = pregnant()
    assert not any(lp.snapshot(s, "u1")["partner_sharing"].values())
    assert all(pc.partner_may_receive(s, "u1", c) is False for c in lp.PARTNER_CATEGORIES)


def test_granting_one_category_does_not_grant_others():
    s = pregnant()
    pc.set_partner_permission(s, "u1", actor="user", category="support_updates", granted=True, now=T0)
    on = [c for c in lp.PARTNER_CATEGORIES if pc.partner_may_receive(s, "u1", c)]
    assert on == ["support_updates"]


@pytest.mark.parametrize("kwargs,reason", [
    ({"actor": "partner", "category": "support_updates", "granted": True}, "actor_not_authorized"),
    ({"actor": "user", "category": "made_up", "granted": True}, "unknown_category"),
    ({"actor": "user", "category": "support_updates", "granted": "yes"}, "invalid_value"),
    ({"actor": "user", "category": "support_updates", "granted": 1}, "invalid_value"),
])
def test_permission_changes_are_validated(kwargs, reason):
    s = pregnant()
    assert pc.set_partner_permission(s, "u1", **kwargs)["reason"] == reason
    assert pc.partner_may_receive(s, "u1", "support_updates") is False


def test_permission_changes_are_idempotent_and_logged_once():
    s = pregnant()
    pc.set_partner_permission(s, "u1", actor="user", category="support_updates", granted=True, now=T0)
    again = pc.set_partner_permission(s, "u1", actor="user", category="support_updates", granted=True, now=T0)
    assert again["status"] == "duplicate_ignored"
    assert sum(1 for e in s.events if e["event_type"] == "partner_permission_changed") == 1


def test_unknown_users_and_categories_never_receive():
    s = pregnant()
    assert pc.partner_may_receive(s, "ghost", "support_updates") is False
    assert pc.partner_may_receive(s, "u1", "made_up") is False
    assert pc.set_partner_permission(s, "ghost", actor="user", category="support_updates", granted=True)["reason"] == "unknown_user"


# ---------------------------------------------------------------- delivery failure
def test_delivery_failure_changes_no_state_and_never_creates_a_loss():
    s, r = with_check_in()
    out = ci.record_delivery_outcome(s, "u1", r["check_in_id"], False, now=days(14))
    assert out["status"] == "applied" and out["state_changed"] is False
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"
    assert s.records["u1"].pending_check_in is True and s.audit_rows == []


def test_delivery_outcome_is_validated():
    s, r = with_check_in()
    assert ci.record_delivery_outcome(s, "u1", "chk_9999", True)["reason"] == "unknown_check_in"
    assert ci.record_delivery_outcome(s, "u1", r["check_in_id"], "yes")["reason"] == "invalid_value"
    assert ci.record_delivery_outcome(s, "ghost", "chk_0001", True)["reason"] == "unknown_check_in"


# ---------------------------------------------------------------- event log hygiene
def test_event_log_has_no_free_text_and_no_partner_identity():
    s = pregnant()
    pc.set_partner_permission(s, "u1", actor="user", category="inactivity_check_in_notification", granted=True, now=T0)
    _, r = None, ci.evaluate_check_in(s, "u1", CFG, now=days(14))
    ci.record_delivery_outcome(s, "u1", r["check_in_id"], True, now=days(14))
    ci.respond_to_check_in(s, "u1", actor="user", response="later", now=days(15))
    allowed_keys = {"event_type", "event_id", "user_id", "timestamp", "check_in_id", "attempt", "response",
                    "delivered", "category", "granted", "state_before", "state_after"}
    for e in s.events:
        assert set(e) <= allowed_keys
        assert all(isinstance(v, (str, int, bool)) for v in e.values())
        assert "partner_id" not in e


def test_existing_loss_protocol_behaviour_is_unchanged():
    s = pregnant()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=days(1))
    assert r["status"] == "applied" and list(s.audit_rows[0]) == lp.AUDIT_COLUMNS
