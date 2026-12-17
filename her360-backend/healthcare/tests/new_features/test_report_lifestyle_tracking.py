import pathlib, sys
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "pcos"))
from pcos_report_explainer import explain_report, to_ultrasound_envelope   # noqa: E402
from pcos_lifestyle import activity_targets, recommend                     # noqa: E402
from pcos_tracking import analyse_log, weekly                              # noqa: E402

codes = lambda env: {w["code"] for w in env["warnings"]}


# ---------- report explainer (2023 guideline rec 1.4.4-1.4.7) ----------
def test_report_20_follicles_meets_pcom():
    r = explain_report(age=25, age_at_first_period=12, follicles_left=20)
    assert r["result"]["pcom"] == "met" and r["result"]["marker_used"] == "follicle_number_per_ovary"

def test_report_19_follicles_does_not():
    r = explain_report(age=25, age_at_first_period=12, follicles_left=19, follicles_right=12)
    assert r["result"]["pcom"] == "not_met" and r["result"]["suggest_doctor"] is False

def test_report_uses_the_higher_ovary():
    assert explain_report(age=25, age_at_first_period=12, follicles_left=5, follicles_right=22)["result"]["pcom"] == "met"

def test_report_volume_only_is_secondary_marker():
    r = explain_report(age=25, age_at_first_period=12, volume_left_ml=10.0)
    assert r["result"]["pcom"] == "met" and "SECONDARY_MARKER" in codes(r)
    assert explain_report(age=25, age_at_first_period=12, volume_left_ml=9.9)["result"]["pcom"] == "not_met"

def test_report_markers_disagree_warns():
    r = explain_report(age=25, age_at_first_period=12, follicles_left=12, volume_left_ml=14)
    assert r["result"]["pcom"] == "not_met" and "MARKERS_DISAGREE" in codes(r)

def test_report_adolescent_not_assessed():
    r = explain_report(age=17, age_at_first_period=12, follicles_left=30)
    assert r["result"]["pcom"] == "not_assessed" and "ADOLESCENT_NO_PCOM_CRITERIA" in codes(r)

def test_report_no_numbers_and_transabdominal():
    assert explain_report(age=25)["status"] == "insufficient_data"
    assert "TRANSABDOMINAL" in codes(explain_report(age=25, age_at_first_period=12, follicles_left=21, scan_route="transabdominal"))

def test_report_paused_in_pregnancy():
    assert explain_report(age=25, follicles_left=30, reproductive_state="active_pregnancy")["status"] == "paused"

def test_report_maps_to_summary_finding():
    met = to_ultrasound_envelope(explain_report(age=25, age_at_first_period=12, follicles_left=25))
    assert met["result"]["ultrasound_finding"] == "pcom_pattern_likely"


# ---------- lifestyle (rec 3.4.3, 3.3) ----------
def test_activity_targets_by_age_and_goal():
    assert activity_targets(25)["moderate_min_per_week"] == 150
    assert activity_targets(25, "weight_loss")["moderate_min_per_week"] == 250
    assert activity_targets(16)["group"] == "adolescent" and activity_targets(16)["strength_days_per_week"] == 3

def test_recommend_items_are_complete_and_sourced():
    out = recommend(age=25, diagnosed=True, symptoms=["low_mood", "fatigue"], diet_preference="vegetarian")
    items = out["items"] if isinstance(out, dict) else out
    assert len(items) >= 5
    for it in items:
        assert it["title"] and it["message"] and it["source"] and it["category"] in {"exercise", "diet", "symptoms", "wellbeing", "care"}
    assert any(it["category"] == "diet" for it in items)


# ---------- tracking ----------
def _log(today, weeks=6, better=True):
    out = []
    for i in range(weeks * 7):
        d = today - timedelta(days=weeks * 7 - 1 - i); k = i / (weeks * 7)
        out.append(dict(day=d, moderate_min=20 + (20 * k if better else -15 * k), weight_kg=70 - (2 * k if better else -2 * k),
                        acne=6 - (3 * k if better else -3 * k), strength=(i % 7 in (1, 4))))
    return out

def test_weekly_vigorous_counts_double():
    rows = weekly([dict(day=date(2026, 12, 7), moderate_min=30, vigorous_min=10)])
    assert rows[0]["active_min"] == 50

def test_trends_improving_and_worsening():
    today = date(2026, 12, 13)
    good = {t["measure"]: t["direction"] for t in analyse_log(_log(today, better=True), age=25, today=today)["trends"]}
    bad = {t["measure"]: t["direction"] for t in analyse_log(_log(today, better=False), age=25, today=today)["trends"]}
    assert good["weight_kg"] == "improving" and good["acne"] == "improving"
    assert bad["weight_kg"] == "worsening" and bad["acne"] == "worsening"

def test_trends_need_data():
    assert analyse_log([], today=date(2026, 12, 13))["status"] == "insufficient_data"

def test_running_week_does_not_drag_down_totals():
    # steady 30 min every day for 4 full weeks, then only Monday of the current week logged
    today = date(2026, 12, 14)          # a Monday
    entries = [dict(day=today - timedelta(days=i), moderate_min=30) for i in range(0, 29)]
    t = {x["measure"]: x for x in analyse_log(entries, today=today)["trends"]}
    assert t["active_min"]["direction"] != "worsening"
