"""
Try the Menstrual and PCOS submodules on made-up users.

Run from the HER360-Healthcare-ML folder:
    python notebooks/try_menstrual_pcos.py
Change the users below and run again to see how the answers change.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "models" / "menstrual"))
sys.path.insert(0, str(ROOT / "models" / "pcos"))

from menstrual_service import analyse_cycles
from pcos_service import screen_pcos

# ---------------- edit these ----------------
MENSTRUAL_USERS = {
    "Regular cycles": dict(user_id="a", age=22, period_start_dates=[
        "2026-06-01", "2026-06-29", "2026-07-28", "2026-08-25", "2026-09-23", "2026-10-21", "2026-11-19"]),
    "Very variable cycles": dict(user_id="b", age=22, period_start_dates=[
        "2026-05-01", "2026-05-26", "2026-07-01", "2026-07-27", "2026-09-06", "2026-10-06", "2026-11-05"]),
    "Only one period logged": dict(user_id="c", age=30, period_start_dates=["2026-11-10"]),
    "Postpartum (paused)": dict(user_id="d", age=29, reproductive_state="postpartum",
                                period_start_dates=["2026-09-01", "2026-09-29", "2026-10-27"]),
}
PCOS_USERS = {
    "Many symptoms": dict(user_id="e", age=22, irregular_cycles=True, weight_gain=True,
                          excess_hair_growth=True, skin_darkening=False, pimples=True),
    "No symptoms": dict(user_id="f", age=30, irregular_cycles=False, weight_gain=False,
                        excess_hair_growth=False, skin_darkening=False, pimples=False),
    "Said regular, but log says irregular": dict(user_id="g", age=24, irregular_cycles=False, weight_gain=True,
                                                 excess_hair_growth=False, skin_darkening=False, pimples=True,
                                                 logged_cycle_pattern="irregular"),
    "Only two answers": dict(user_id="h", age=24, pimples=True, weight_gain=True),
}
# --------------------------------------------


def show(title, out, lines):
    print(f"\n=== {title} ===")
    print(f"status: {out['status']}")
    for line in lines:
        if line:
            print(line)
    for w in out["warnings"]:
        print(f"  note: {w['message']}")


for name, user in MENSTRUAL_USERS.items():
    out = analyse_cycles(user)
    r = out["result"]
    show(f"Menstrual - {name}", out, [
        f"next period between {r['next_start_low']} and {r['next_start_high']}" if r["next_start_low"] else None,
        f"cycles: {r['cycle_regularity']}" if r["cycle_regularity"] else None,
    ])

for name, user in PCOS_USERS.items():
    out = screen_pcos(user)
    r = out["result"]
    show(f"PCOS - {name}", out, [
        f"risk band: {r['risk_band']}" if r["risk_band"] else None,
        f"raising: {', '.join(r['main_reasons_raising'])}" if r["main_reasons_raising"] else None,
        f"lowering: {', '.join(r['main_reasons_lowering'])}" if r["main_reasons_lowering"] else None,
        "suggests seeing a doctor" if r["suggest_doctor"] else None,
    ])


# ---------------- features added on 5 Dec ----------------
from datetime import date, timedelta

from menstrual_guidance import build_guidance
from pcos_adaptive import next_question
from pcos_management import build_plan
from pcos_monitoring import track
from pcos_predictor import load_model
from symptom_analysis import analyse_symptoms

print("\n\n######## PCOS: management plan for 'Many symptoms' ########")
for item in build_plan(screen_pcos(PCOS_USERS["Many symptoms"]), age=22)["items"]:
    print(f"  {item['priority']}. {item['title']}: {item['message']}")

print("\n######## PCOS: adaptive questions (one woman, answering yes to everything) ########")
model = load_model(str(ROOT / "models" / "pcos" / "pcos_model.json"))
truth, answers = dict(irregular_cycles=1, weight_gain=1, excess_hair_growth=1, skin_darkening=1, pimples=1), {}
while True:
    q, band = next_question(model, 22, answers)
    if q is None:
        print(f"  stopped after {len(answers)} of 5 questions: band '{band}' is already certain")
        break
    print(f"  asks: {q} -> yes")
    answers[q] = truth[q]

print("\n######## PCOS: monitoring two screens 6 months apart ########")
no = {k: False for k in truth}
print(" ", track([dict(screened_on=date(2026, 5, 1), answers=no, risk_band="low"),
                  dict(screened_on=date(2026, 11, 1), answers={**no, "excess_hair_growth": True}, risk_band="moderate")]))

print("\n######## Menstrual: symptom log (MADE-UP log: pain rising, low mood before periods) ########")
starts = [date(2026, 1, 1) + timedelta(days=28 * i) for i in range(7)]
log = []
for i, (s, nxt) in enumerate(zip(starts, starts[1:])):
    for k in range(28):
        d = s + timedelta(days=k)
        log.append(dict(day=d, flow="medium" if k < 5 else "none", pain=(2 + i) if k < 3 else 0,
                        symptoms=["low_mood"] if d >= nxt - timedelta(days=7) else []))
summary = analyse_symptoms(starts, log)
print("  summary:", {k: summary[k] for k in ("typical_period_pain", "pain_trend", "cyclical_symptoms")})
env = analyse_cycles(dict(user_id="z", age=24, period_start_dates=[d.isoformat() for d in starts]), today=date(2026, 7, 1))
for item in build_guidance(env, age=24, symptom_summary=summary)["items"]:
    print(f"  {item['priority']}. {item['title']}: {item['message']}")
