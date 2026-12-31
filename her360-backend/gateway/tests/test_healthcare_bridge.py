"""Menstrual/PCOS  <->  Fertility/Mental Health: the data that passes between them, end to end through the API."""
from datetime import date, timedelta

T = date.today()


def _dates(lengths, last_days_ago=10):
    ds = [T - timedelta(days=last_days_ago)]
    for L in reversed(lengths):
        ds.insert(0, ds[0] - timedelta(days=L))
    return [d.isoformat() for d in ds]


def _log(client, uid, H, dates):
    if dates:
        assert client.post(f"/healthcare/users/{uid}/periods", json=dict(dates=dates), headers=H).status_code == 200


def _overview(client, H, v=None):
    r = client.get("/integrated/me/cycle-overview" + (f"?fertility_version={v}" if v else ""), headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_regular_cycles_flow_into_fertility(client, user):
    uid, H = user
    _log(client, uid, H, _dates([28, 29, 28, 30, 28]))
    o = _overview(client, H)
    m, f = o["menstrual"]["result"], o["fertility"]
    assert o["menstrual"]["status"] == "success" and f["status"] == "success"
    assert f["result"]["range_start_date"] and f["result"]["confidence_label"] == "moderate"
    assert o["cycle_context"]["cycle_day"] == 11 and o["cycle_context"]["cycle_phase"] in ("follicular", "estimated_fertile_window")
    # Fertility's day 1 is Menstrual's last period date
    assert f["result"]["estimated_ovulation_date"] == (date.fromisoformat(m["last_period_date"]) + timedelta(days=f["result"]["estimated_ovulation_day"] - 1)).isoformat()
    assert [c["submodule"] for c in o["coordinator"]] == ["Menstrual", "Fertility"]


def test_one_period_is_insufficient_in_both(client, user):
    uid, H = user
    _log(client, uid, H, _dates([]))
    o = _overview(client, H)
    assert o["menstrual"]["status"] == "insufficient_data" and o["fertility"]["status"] == "insufficient_data"


def test_no_period_logged_is_insufficient_not_error(client, user):
    """Gap 2: Fertility alone answered 'error' when Menstrual had no last period date."""
    uid, H = user
    o = _overview(client, H)
    assert o["fertility"]["status"] == "insufficient_data"
    assert o["cycle_context"]["cycle_phase"] == "unknown"


def test_irregular_cycles_menstrual_refuses_and_fertility_abstains(client, user):
    uid, H = user
    _log(client, uid, H, _dates([24, 41, 30, 52, 27]))
    o = _overview(client, H)
    assert o["menstrual"]["result"]["menstrual_history_reliable"] is False
    assert o["fertility"]["status"] == "abstained"                         # v2: no date when cycles are this irregular
    v1 = _overview(client, H, "v1")["fertility"]
    assert v1["status"] == "success" and v1["result"]["confidence_label"] == "low"   # v1 would still show a date
    assert "IRREGULAR_CYCLES_REPORTED" in [w["code"] for w in v1["warnings"]]


def test_confirmed_pcos_diagnosis_reaches_fertility_but_a_screen_band_does_not(client, user):
    uid, H = user
    _log(client, uid, H, _dates([28, 29, 28, 30, 28]))
    client.post(f"/healthcare/users/{uid}/pcos/screen", json=dict(weight_gain=True, excess_hair_growth=True,
                skin_darkening=True, pimples=True), headers=H)
    assert "PCOS_NOT_MODELLED" not in [w["code"] for w in _overview(client, H)["fertility"]["warnings"]]
    client.post(f"/healthcare/users/{uid}/diagnosed", json=dict(diagnosed=True), headers=H)
    f = _overview(client, H)["fertility"]
    assert "PCOS_NOT_MODELLED" in [w["code"] for w in f["warnings"]] and f["result"]["confidence_label"] == "low"


def test_one_reproductive_state_pauses_every_cycle_feature(client, user):
    """Gap 1: Fertility alone answered 'error' for a paused user. Now everything says 'paused' and gives no reason."""
    uid, H = user
    _log(client, uid, H, _dates([28, 29, 28]))
    assert client.put("/integrated/me/reproductive-state", json=dict(reproductive_state="loss_confirmed"), headers=H).status_code == 200
    o = _overview(client, H)
    assert o["menstrual"]["status"] == "paused" and o["fertility"]["status"] == "paused" and o["cycle_context"] == {}
    text = str(o).lower()
    assert "loss" not in text and "pregnan" not in text and "postpartum" not in text
    assert all(c["assessment"] == "paused" for c in o["coordinator"])
    s = client.post(f"/healthcare/users/{uid}/pcos/screen", json=dict(pimples=True), headers=H).json()
    assert s["screen"]["status"] == "paused"
    # Mental Health support must keep working when cycle features are paused
    assert client.post("/mental-health/support-plan", json=dict(user_text="I feel very sad and tired"), headers=H).status_code == 200
    client.put("/integrated/me/reproductive-state", json=dict(reproductive_state="cycle_tracking"), headers=H)
    assert _overview(client, H)["menstrual"]["status"] == "success"


def test_coordinator_payload_has_every_healthcare_submodule(client, user):
    uid, H = user
    _log(client, uid, H, _dates([28, 29, 28, 30, 28]))
    r = client.post(f"/healthcare/users/{uid}/pcos/screen", json=dict(weight_gain=False, excess_hair_growth=False,
                    skin_darkening=False, pimples=True), headers=H)
    assert r.json()["screen"]["status"] == "success"
    client.post("/mental-health/support-plan", json=dict(user_text="stressed about exams and not sleeping", stress_intensity_0_10=6), headers=H)
    p = client.get("/integrated/me/coordinator-payload", headers=H).json()
    subs = [r["submodule"] for r in p["results"]]
    assert subs == ["Menstrual", "Fertility", "PCOS", "Mental Health"]
    for r in p["results"]:
        assert {"submodule", "assessment", "flags", "recommendations", "limitations", "source"} <= set(r)
        assert r["source"]["contract_version"].startswith("coordinator-draft-0.")


def test_every_module_uses_the_same_database(client):
    from sqlalchemy import inspect
    from gateway.accounts import engine
    tables = set(inspect(engine).get_table_names())
    assert {"her360_users", "hc_users", "hc_periods", "mh_checkins", "mh_support_plans", "partner_connections"} <= tables


def test_logged_ovulation_signs_give_a_window_where_the_calendar_cannot(client, user):
    """Irregular cycles + diagnosed PCOS: Fertility abstained and there was nowhere to enter the signs it asked for."""
    uid, H = user
    _log(client, uid, H, _dates([29, 45, 33, 52, 31]))
    client.post(f"/healthcare/users/{uid}/diagnosed", json=dict(diagnosed=True), headers=H)
    assert _overview(client, H)["fertility"]["status"] == "abstained"
    d = lambda n: (T - timedelta(days=n)).isoformat()
    for n in (30, 1, 0):                                     # one from an earlier cycle, then two positive days in a row
        assert client.post("/integrated/me/fertility-signs", json=dict(day=d(n), sign="lh_positive"), headers=H).status_code == 200
    o = _overview(client, H)
    r = o["fertility"]["result"]
    assert o["fertility"]["status"] == "success" and r["cycle_type_used"] == "observed_signs"
    assert r["range_start_date"] == d(1) and r["range_end_date"] == d(-1)      # counted from the first positive day
    assert o["cycle_context"]["cycle_phase"] == "estimated_fertile_window"
    for n in (1, 0):
        client.delete(f"/integrated/me/fertility-signs?day={d(n)}&sign=lh_positive", headers=H)
    assert _overview(client, H)["fertility"]["status"] == "abstained"


def test_ovulation_signs_are_private_and_validated(client, user):
    uid, H = user
    tomorrow = (T + timedelta(days=1)).isoformat()
    assert client.post("/integrated/me/fertility-signs", json=dict(day=tomorrow, sign="lh_positive"), headers=H).status_code == 422
    assert client.post("/integrated/me/fertility-signs", json=dict(day=T.isoformat(), sign="guess"), headers=H).status_code == 422
    assert client.get("/integrated/me/fertility-signs").status_code == 401
