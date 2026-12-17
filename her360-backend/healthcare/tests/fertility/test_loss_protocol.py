import sys, pathlib, json
from datetime import date, datetime, timedelta, timezone
import pytest

ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "models" / "fertility").exists())
sys.path.insert(0, str(ROOT / "models" / "fertility" / "loss_sensitive_protocol"))
sys.path.insert(0, str(ROOT / "models" / "fertility" / "ovulation_predictor"))
import loss_protocol as lp
import ovulation_service as svc

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=IST)
LOSS_DATE = date(2026, 11, 25)
ART = {"model_version": "test-v0", "offset_days": -13.3333, "interval_half_width_days": 3.67}
SERVICE_TODAY = date(2026, 12, 10)


def pregnant_store(user="u1"):
    s = lp.ProtocolStore()
    r = lp.register_pregnancy(s, user, actor="user", confirmation=True, now=NOW)
    assert r["status"] == "applied"
    return s


def lost_store(user="u1", **kw):
    s = pregnant_store(user)
    r = lp.confirm_loss(s, user, confirmation=True, actor="user", now=NOW, loss_date=LOSS_DATE, **kw)
    assert r["status"] == "applied"
    return s


def predictor_status(store, user="u1", last_period="2026-11-28"):
    gate = lp.predictor_gate(store, user)
    r = svc.predict_ovulation({"user_id": user, "last_period_date": last_period,
                               "previous_cycle_lengths": [28, 28, 28],
                               "reproductive_state": gate["reproductive_state_for_predictor"]},
                              artefact=ART, today=SERVICE_TODAY)
    return r["status"]


# ---------------------------------------------------------------- registration
def test_register_requires_user_and_true_boolean():
    s = lp.ProtocolStore()
    assert lp.register_pregnancy(s, "u1", actor="partner", confirmation=True)["reason"] == "actor_not_authorized"
    assert lp.register_pregnancy(s, "u1", actor="user", confirmation="yes")["reason"] == "invalid_confirmation"
    assert lp.register_pregnancy(s, "u1", actor="user", confirmation=False)["reason"] == "not_confirmed"
    assert s.records == {}


def test_register_twice_is_idempotent():
    s = pregnant_store()
    assert lp.register_pregnancy(s, "u1", actor="user", confirmation=True)["status"] == "duplicate_ignored"
    assert len(s.records["u1"].history) == 1


# ---------------------------------------------------------------- explicit loss confirmation
def test_confirmed_loss_applies_protective_workflow():
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW, loss_date=LOSS_DATE)
    snap = lp.snapshot(s, "u1")
    assert r["status"] == "applied" and snap["workflow_state"] == "loss_confirmed"
    assert set(snap["notifications_paused"]) == set(lp.PREGNANCY_NOTIFICATION_CATEGORIES)
    assert snap["features"] == {"ovulation_predictor": False, "cycle_tracking": False, "fertility_reminders": False}
    assert r["support_pathway"]["available"] is True and len(r["support_pathway"]["resources"]) == 6
    assert r["predictor_signal"] == "paused"
    assert all(m.startswith("MSG_") for m in r["message_ids"])


def test_loss_without_true_confirmation_is_rejected_and_changes_nothing():
    s = pregnant_store()
    before = lp.snapshot(s, "u1")
    r = lp.confirm_loss(s, "u1", confirmation=False, actor="user", now=NOW)
    assert r["status"] == "rejected" and r["reason"] == "not_confirmed"
    assert lp.snapshot(s, "u1") == before and s.audit_rows == []


@pytest.mark.parametrize("bad", ["yes", "true", "True", 1, "confirm", None, [True]])
def test_non_boolean_confirmation_is_rejected(bad):
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=bad, actor="user", now=NOW)
    assert r["status"] == "rejected" and r["reason"] == "invalid_confirmation"
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"


@pytest.mark.parametrize("actor", ["partner", "system", "admin", None, ""])
def test_only_the_user_can_confirm_loss(actor):
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor=actor, now=NOW)
    assert r["status"] == "rejected" and r["reason"] == "actor_not_authorized"
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy" and s.audit_rows == []


@pytest.mark.parametrize("signal", ["inactivity", "missed_period", "silence", "non_response",
                                    "partner_statement", "ml_prediction", "anything_else", 42])
def test_inferred_signals_can_never_create_a_loss(signal):
    s = pregnant_store()
    r = lp.infer_loss_from_signal(s, "u1", signal)
    assert r["status"] == "rejected" and r["reason"] == "inference_not_allowed"
    assert lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy" and s.audit_rows == []


def test_loss_only_allowed_from_active_pregnancy():
    s = lp.ProtocolStore()
    lp.record_activity(s, "nobody")
    assert lp.confirm_loss(s, "nobody", confirmation=True, actor="user")["reason"] == "unknown_user"
    s.records["u2"] = lp.UserRecord(user_id="u2")          # never registered a pregnancy
    r = lp.confirm_loss(s, "u2", confirmation=True, actor="user", now=NOW)
    assert r["status"] == "rejected" and r["reason"] == "transition_not_allowed"


def test_duplicate_confirmation_is_idempotent():
    s = lost_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW)
    assert r["status"] == "duplicate_ignored" and len(s.audit_rows) == 1


def test_same_event_id_is_idempotent():
    s = pregnant_store()
    a = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW, event_id="evt_x")
    b = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW, event_id="evt_x")
    assert a["status"] == "applied" and b["status"] == "duplicate_ignored" and len(s.audit_rows) == 1


@pytest.mark.parametrize("bad_date", [date(2026, 12, 31), "2026-11-25", datetime(2026, 11, 25, 1, 0)])
def test_invalid_loss_date_is_rejected(bad_date):
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW, loss_date=bad_date)
    assert r["reason"] == "invalid_loss_date" and lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"


def test_loss_date_is_optional():
    s = pregnant_store()
    assert lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW)["status"] == "applied"


# ---------------------------------------------------------------- partner privacy
def test_no_partner_disclosure_by_default():
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW)
    assert r["partner_effects"] == []
    assert not any(lp.snapshot(s, "u1")["partner_sharing"].values())


def test_partner_sharing_is_category_specific():
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW,
                        partner_sharing_preference={"pregnancy_loss_information": True, "recovery_progress": False})
    assert r["partner_effects"] == [{"action": "share_category", "category": "pregnancy_loss_information"}]
    sharing = lp.snapshot(s, "u1")["partner_sharing"]
    assert sharing["pregnancy_loss_information"] is True
    assert [k for k, v in sharing.items() if v] == ["pregnancy_loss_information"]


def test_other_permissions_do_not_imply_loss_sharing():
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW,
                        partner_sharing_preference={"pregnancy_status": True, "pregnancy_updates": True})
    assert r["partner_effects"] == []


@pytest.mark.parametrize("bad", [{"made_up_category": True}, {"pregnancy_status": "yes"}, ["pregnancy_status"]])
def test_invalid_partner_preference_is_rejected(bad):
    s = pregnant_store()
    r = lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW, partner_sharing_preference=bad)
    assert r["reason"] == "invalid_partner_preference" and lp.snapshot(s, "u1")["workflow_state"] == "active_pregnancy"


# ---------------------------------------------------------------- audit
def test_audit_row_has_exactly_the_14_template_columns():
    s = lost_store()
    assert len(s.audit_rows) == 1
    row = s.audit_rows[0]
    assert list(row) == lp.AUDIT_COLUMNS and len(row) == 14
    assert row["pregnancy_status_before"] == "active_pregnancy" and row["state_after"] == "loss_confirmed"
    assert row["loss_status_user_confirmed"] is True and row["loss_date_optional"] == "2026-11-25"
    assert row["actor_confirmation"] == "user_explicit_confirmation"


def test_audit_rows_contain_no_free_text_and_valid_json_columns():
    s = lost_store(support_preference={"follow_up_notifications": True})
    row = s.audit_rows[0]
    for col in [c for c in lp.AUDIT_COLUMNS if c.endswith("_json")]:
        assert isinstance(json.loads(row[col]), (dict, list))
    assert all(isinstance(v, (str, bool)) for v in row.values())


def test_rejected_requests_write_no_audit_row():
    s = pregnant_store()
    lp.confirm_loss(s, "u1", confirmation="yes", actor="user")
    lp.confirm_loss(s, "u1", confirmation=True, actor="partner")
    lp.infer_loss_from_signal(s, "u1", "inactivity")
    assert s.audit_rows == []


# ---------------------------------------------------------------- support pathway
def test_support_is_available_without_the_user_opting_in_and_never_forced():
    s = lost_store()
    assert lp.snapshot(s, "u1")["support_pathway_available"] is True
    assert lp.snapshot(s, "u1")["dismissed_resources"] == []


def test_declining_one_resource_keeps_other_support_available():
    s = lost_store()
    r = lp.choose_support(s, "u1", actor="user", dismiss_resource_ids=["SUP-INFO-001"], open_resource_ids=["SUP-EMOTIONAL-001"])
    ids = [x["resource_id"] for x in r["support_pathway"]["resources"]]
    assert r["status"] == "applied" and "SUP-INFO-001" not in ids and len(ids) == 5
    assert lp.snapshot(s, "u1")["support_pathway_available"] is True
    assert lp.snapshot(s, "u1")["workflow_state"] == "loss_confirmed"
    assert len(s.audit_rows) == 2 and list(s.audit_rows[1]) == lp.AUDIT_COLUMNS


def test_a_dismissed_resource_can_be_opened_again():
    s = lost_store()
    lp.choose_support(s, "u1", actor="user", dismiss_resource_ids=["SUP-INFO-001"])
    r = lp.choose_support(s, "u1", actor="user", open_resource_ids=["SUP-INFO-001"])
    assert "SUP-INFO-001" in [x["resource_id"] for x in r["support_pathway"]["resources"]]


@pytest.mark.parametrize("kwargs,reason", [
    ({"open_resource_ids": ["NOPE"]}, "unknown_resource"),
    ({"open_resource_ids": ["SUP-INFO-001"], "dismiss_resource_ids": ["SUP-INFO-001"]}, "conflicting_choice"),
    ({"follow_up_notifications": "yes"}, "invalid_support_preference"),
])
def test_support_choices_are_validated(kwargs, reason):
    s = lost_store()
    assert lp.choose_support(s, "u1", actor="user", **kwargs)["reason"] == reason


def test_support_catalogue_contains_ids_only_no_advice_text():
    for item in lp.SUPPORT_CATALOGUE:
        assert set(item) == {"resource_id", "category", "review_status"}
        assert item["review_status"] == "pending_review"


def test_partner_cannot_choose_support():
    s = lost_store()
    assert lp.choose_support(s, "u1", actor="partner", open_resource_ids=["SUP-INFO-001"])["reason"] == "actor_not_authorized"


# ---------------------------------------------------------------- reactivation
def test_reactivating_only_the_predictor_is_granular_and_needs_current_cycle_info():
    s = lost_store()
    r = lp.reactivate(s, "u1", actor="user", approved_features=["ovulation_predictor"], now=NOW)
    snap = lp.snapshot(s, "u1")
    assert r["status"] == "applied" and snap["workflow_state"] == "reactivation_pending"
    assert r["predictor_signal"] == "paused" and lp.predictor_gate(s, "u1")["needs_current_cycle_info"] is True
    assert snap["features"] == {"ovulation_predictor": True, "cycle_tracking": False, "fertility_reminders": False}
    assert set(snap["notifications_paused"]) == set(lp.PREGNANCY_NOTIFICATION_CATEGORIES)   # unrelated stays paused
    assert r["message_ids"] == [lp.MSG_REACTIVATION_NEEDS_CYCLE_INFO]


def test_predictor_resumes_only_after_a_current_period_date():
    s = lost_store()
    lp.reactivate(s, "u1", actor="user", approved_features=["ovulation_predictor"], now=NOW)
    r = lp.provide_current_cycle_info(s, "u1", actor="user", last_period_date=date(2026, 11, 28), now=NOW)
    assert r["status"] == "applied" and r["predictor_signal"] == "cycle_tracking"
    assert lp.snapshot(s, "u1")["workflow_state"] == "fertility_features_active"
    assert lp.predictor_gate(s, "u1")["reproductive_state_for_predictor"] == "cycle_tracking"


def test_reactivation_with_current_date_in_one_step():
    s = lost_store()
    r = lp.reactivate(s, "u1", actor="user", approved_features=["ovulation_predictor"],
                      current_last_period_date=date(2026, 11, 28), now=NOW)
    assert r["workflow_state"] == "fertility_features_active" and r["predictor_signal"] == "cycle_tracking"


@pytest.mark.parametrize("stale", [date(2026, 11, 20), LOSS_DATE, date(2026, 12, 31), "2026-12-02"])
def test_stale_or_invalid_cycle_date_is_rejected_and_changes_nothing(stale):
    s = lost_store()
    before = lp.snapshot(s, "u1")
    r = lp.reactivate(s, "u1", actor="user", approved_features=["ovulation_predictor"],
                      current_last_period_date=stale, now=NOW)
    assert r["reason"] == "stale_or_invalid_cycle_date" and lp.snapshot(s, "u1") == before and len(s.audit_rows) == 1


def test_reactivating_another_feature_does_not_resume_the_predictor():
    s = lost_store()
    r = lp.reactivate(s, "u1", actor="user", approved_features=["cycle_tracking"], now=NOW)
    assert r["workflow_state"] == "fertility_features_active"
    assert lp.predictor_gate(s, "u1")["reproductive_state_for_predictor"] == "paused"
    assert lp.snapshot(s, "u1")["features"]["ovulation_predictor"] is False


def test_resuming_one_notification_category_leaves_the_rest_paused():
    s = lost_store()
    lp.reactivate(s, "u1", actor="user", approved_features=["fertility_reminders"],
                  resume_notifications=["pregnancy_reminders"], now=NOW)
    paused = lp.snapshot(s, "u1")["notifications_paused"]
    assert "pregnancy_reminders" not in paused and len(paused) == 3


@pytest.mark.parametrize("kwargs,reason", [
    ({"actor": "partner", "approved_features": ["cycle_tracking"]}, "actor_not_authorized"),
    ({"actor": "user", "approved_features": []}, "no_feature_selected"),
    ({"actor": "user", "approved_features": ["made_up"]}, "unknown_setting"),
    ({"actor": "user", "approved_features": ["cycle_tracking"], "resume_notifications": ["made_up"]}, "unknown_setting"),
])
def test_reactivation_is_validated(kwargs, reason):
    s = lost_store()
    assert lp.reactivate(s, "u1", now=NOW, **kwargs)["reason"] == reason
    assert lp.snapshot(s, "u1")["workflow_state"] == "loss_confirmed"


def test_reactivation_not_allowed_during_active_pregnancy():
    s = pregnant_store()
    assert lp.reactivate(s, "u1", actor="user", approved_features=["cycle_tracking"])["reason"] == "transition_not_allowed"


def test_provide_cycle_info_needs_a_pending_reactivation():
    s = lost_store()
    assert lp.provide_current_cycle_info(s, "u1", actor="user", last_period_date=date(2026, 11, 28),
                                         now=NOW)["reason"] == "transition_not_allowed"


def test_reactivation_audit_rows():
    s = lost_store()
    lp.reactivate(s, "u1", actor="user", approved_features=["ovulation_predictor"], now=NOW)
    lp.provide_current_cycle_info(s, "u1", actor="user", last_period_date=date(2026, 11, 28), now=NOW)
    assert len(s.audit_rows) == 3 and all(list(r) == lp.AUDIT_COLUMNS for r in s.audit_rows)
    assert [r["state_after"] for r in s.audit_rows] == ["loss_confirmed", "reactivation_pending", "fertility_features_active"]
    assert json.loads(s.audit_rows[1]["reactivation_preference_json"])["features"] == ["ovulation_predictor"]


# ---------------------------------------------------------------- history preserved
def test_history_is_preserved_through_loss_and_reactivation():
    s = lost_store()
    lp.reactivate(s, "u1", actor="user", approved_features=["cycle_tracking"], now=NOW)
    hist = lp.snapshot(s, "u1")["history"]
    assert len(hist) == 1 and hist[0]["outcome"] == "loss_confirmed" and hist[0]["loss_date"] == "2026-11-25"


# ---------------------------------------------------------------- inactivity is not a confirmation
def test_app_activity_does_not_change_pregnancy_status():
    s = pregnant_store()
    lp.record_activity(s, "u1", now=NOW + timedelta(days=90))
    rec = s.records["u1"]
    assert rec.workflow_state == "active_pregnancy" and rec.last_app_activity_at != rec.last_confirmed_status_at


# ---------------------------------------------------------------- predictor integration (round trip)
def test_predictor_gate_values_for_each_stage():
    s = lp.ProtocolStore()
    assert lp.predictor_gate(s, "ghost")["reproductive_state_for_predictor"] == "cycle_tracking"
    lp.register_pregnancy(s, "u1", actor="user", confirmation=True, now=NOW)
    assert lp.predictor_gate(s, "u1")["reproductive_state_for_predictor"] == "paused"


def test_full_round_trip_with_the_real_ovulation_predictor():
    s = lp.ProtocolStore()
    # before any pregnancy: normal estimate
    lp.record_activity(s, "u1", now=NOW) if "u1" in s.records else None
    s.records["u1"] = lp.UserRecord(user_id="u1")
    assert predictor_status(s) == "success"
    # pregnancy registered -> paused
    lp.register_pregnancy(s, "u1", actor="user", confirmation=True, now=NOW)
    assert predictor_status(s) == "paused"
    # loss confirmed -> paused
    lp.confirm_loss(s, "u1", confirmation=True, actor="user", now=NOW, loss_date=LOSS_DATE)
    assert predictor_status(s) == "paused"
    # reactivation requested, no current period date yet -> still paused
    lp.reactivate(s, "u1", actor="user", approved_features=["ovulation_predictor"], now=NOW)
    assert predictor_status(s) == "paused"
    # current period date given -> predictor resumes
    lp.provide_current_cycle_info(s, "u1", actor="user", last_period_date=date(2026, 11, 28), now=NOW)
    assert predictor_status(s, last_period="2026-11-28") == "success"


def test_the_predictor_response_never_reveals_why_it_is_paused():
    s = lost_store()
    gate = lp.predictor_gate(s, "u1")
    assert set(gate) == {"reproductive_state_for_predictor", "needs_current_cycle_info"}
    r = svc.predict_ovulation({"user_id": "u1", "last_period_date": "2026-11-28", "previous_cycle_lengths": [28],
                               "reproductive_state": gate["reproductive_state_for_predictor"]},
                              artefact=ART, today=SERVICE_TODAY)
    text = json.dumps(r).lower()
    for word in ["loss", "pregnan", "miscarriage", "postpartum"]:
        assert word not in text
