"""
HER360 Healthcare API, user-based routes (v1): the same Menstrual + PCOS features as healthcare_api.py, but the data is
saved (SQLite on a laptop, PostgreSQL in the team backend; see integration/storage/her360_db.py), so the app only sends
new entries and asks for results. Used by the demo page. All routes are under /healthcare/users.

Nothing here makes new medical decisions: every result comes from the same services as the stateless routes.
"""
import pathlib
import random
import sys
from datetime import date, timedelta
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

ROOT = pathlib.Path(__file__).resolve().parents[2]
for sub in ("integration/storage", "integration/api"):
    sys.path.insert(0, str(ROOT / sub))

import her360_db as db                                                     # noqa: E402
from healthcare_api import (LifestyleDay, ReportRequest, State, SymptomDay, analyse_cycles, analyse_log,  # noqa: E402
                            analyse_scan, analyse_symptoms, build_guidance, build_plan, explain_report,
                            m_adapter, p_adapter, recommend_lifestyle, screen_pcos, summarise, track)
from pcos_report_explainer import to_ultrasound_envelope                   # noqa: E402

router = APIRouter(prefix="/healthcare/users", tags=["healthcare: saved user data"])
Goal = Literal["health", "weight_loss", "prevent_regain"]
SYMPTOM_QS = ["irregular_cycles", "weight_gain", "excess_hair_growth", "skin_darkening", "pimples"]


class UserIn(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.:-]+$")   # team backend's user id
    name: Optional[str] = Field(default=None, max_length=100)
    age: Optional[int] = Field(default=None, ge=10, le=60)
    age_at_first_period: Optional[int] = Field(default=None, ge=8, le=20)
    reproductive_state: Optional[State] = None
    goal: Optional[Goal] = None
    diet_preference: Optional[str] = Field(default=None, max_length=30)


class DiagnosedIn(BaseModel):
    diagnosed: bool = True
    diagnosed_on: Optional[date] = None


class PeriodsIn(BaseModel):
    dates: List[date] = Field(min_length=1)


class ScreenIn(BaseModel):
    irregular_cycles: Optional[bool] = None
    weight_gain: Optional[bool] = None
    excess_hair_growth: Optional[bool] = None
    skin_darkening: Optional[bool] = None
    pimples: Optional[bool] = None


def _user(uid):
    u = db.get_user(uid)
    if not u: raise HTTPException(404, "user not found")
    return u


def _cycle(u):
    return analyse_cycles(dict(user_id=u["id"], period_start_dates=db.get_periods(u["id"]), age=u["age"],
                               age_at_first_period=u["age_at_first_period"],
                               reproductive_state=u["reproductive_state"] or "cycle_tracking"))


def cycle_history(dates):
    """Cycle lengths over time, for the trend chart. Lengths are days between consecutive period starts."""
    d = sorted(dates)
    cyc = [dict(start=a, length_days=(b - a).days) for a, b in zip(d, d[1:])]
    lens = [c["length_days"] for c in cyc]
    stats = dict(cycles=len(lens))
    if lens:
        import statistics as st
        recent = lens[-6:]
        stats.update(mean_days=round(st.mean(lens), 1), shortest=min(lens), longest=max(lens),
                     recent_mean_days=round(st.mean(recent), 1),
                     recent_spread_days=max(recent) - min(recent) if len(recent) > 1 else 0,
                     outside_21_35=sum(l < 21 or l > 35 for l in lens))
    return dict(cycles=cyc, stats=stats)


# ---------------- profile ----------------
@router.post("")
def create_user(u: UserIn):
    if u.id and db.get_user(u.id): raise HTTPException(409, "user id already exists")
    return db.create_user(**u.model_dump())


@router.get("")
def list_users():
    return db.list_users()


@router.get("/{uid}")
def get_user(uid: str):
    u = _user(uid)
    return dict(user=u, periods=len(db.get_periods(uid)), symptom_days=len(db.get_symptom_days(uid)),
                screens=len(db.get_screens(uid)), scans=len(db.get_scans(uid)),
                lifestyle_days=len(db.get_lifestyle_days(uid)))


@router.patch("/{uid}")
def update_user(uid: str, u: UserIn):
    _user(uid); return db.update_user(uid, **u.model_dump())


@router.delete("/{uid}")
def delete_user(uid: str):
    _user(uid); db.delete_user(uid); return dict(deleted=uid)


@router.post("/{uid}/diagnosed")
def set_diagnosed(uid: str, d: DiagnosedIn):
    """The user says a doctor diagnosed PCOS: switches on diagnosed mode (lifestyle log and trends)."""
    _user(uid)
    return db.update_user(uid, diagnosed_pcos=d.diagnosed, diagnosed_on=d.diagnosed_on or (date.today() if d.diagnosed else None))


# ---------------- menstrual ----------------
@router.post("/{uid}/periods")
def add_periods(uid: str, p: PeriodsIn):
    _user(uid)
    if any(x > date.today() for x in p.dates): raise HTTPException(422, "period dates cannot be in the future")
    return dict(period_start_dates=db.add_periods(uid, p.dates))


@router.delete("/{uid}/periods/{d}")
def delete_period(uid: str, d: date):
    _user(uid); db.delete_period(uid, d); return dict(period_start_dates=db.get_periods(uid))


@router.post("/{uid}/symptoms")
def add_symptom_day(uid: str, s: SymptomDay):
    _user(uid); db.add_symptom_day(uid, s.day, s.model_dump()); return dict(saved=str(s.day))


@router.get("/{uid}/menstrual")
def menstrual(uid: str):
    u = _user(uid); cyc = _cycle(u)
    days = db.get_symptom_days(uid)
    sym = analyse_symptoms(db.get_periods(uid), [SymptomDay(**d) for d in days]) if days else None
    return dict(cycle=cyc, symptoms=sym, guidance=build_guidance(cyc, age=u["age"], symptom_summary=sym),
                history=cycle_history(db.get_periods(uid)), coordinator=m_adapter.to_coordinator_format(cyc))


# ---------------- PCOS ----------------
@router.post("/{uid}/pcos/screen")
def pcos_screen(uid: str, a: ScreenIn):
    """Uses the saved age and, when enough periods are logged, the cycle pattern from the log instead of self-report."""
    u = _user(uid)
    payload = {**dict(user_id=uid, age=u["age"], reproductive_state=u["reproductive_state"] or "cycle_tracking"),
               **a.model_dump(), **m_adapter.to_pcos_inputs(_cycle(u))}   # a paused Menstrual result sets the state to paused
    if (u["reproductive_state"] or "cycle_tracking") != "cycle_tracking":
        payload["reproductive_state"] = u["reproductive_state"]            # the profile's own state wins
    env = screen_pcos(payload)
    if env["status"] == "success":
        db.add_screen(uid, date.today(), a.model_dump(), env["result"].get("risk_band"), env)
    return dict(screen=env, plan=build_plan(env, age=u["age"]), coordinator=p_adapter.to_coordinator_format(env))


@router.get("/{uid}/pcos/history")
def pcos_history(uid: str):
    _user(uid); sc = db.get_screens(uid)
    return dict(screens=[dict(screened_on=s["screened_on"], risk_band=s["risk_band"], answers=s["answers"]) for s in sc],
                tracking=track([dict(screened_on=s["screened_on"], answers=s["answers"], risk_band=s["risk_band"]) for s in sc]),
                scans=[{k: v for k, v in s.items() if k != "envelope"} for s in db.get_scans(uid)])


@router.post("/{uid}/pcos/scan")
async def pcos_scan(uid: str, file: UploadFile = File(...)):
    """Ultrasound image check. Only the result and model version are saved, never the image."""
    u = _user(uid)
    env = analyse_scan(await file.read(), uid, age=u["age"], age_at_first_period=u["age_at_first_period"],
                       reproductive_state=u["reproductive_state"] or "cycle_tracking")
    if env["status"] == "success": db.add_scan(uid, date.today(), "image", env)
    return env


class ReportIn(BaseModel):
    follicles_left: Optional[int] = Field(default=None, ge=0, le=100)
    follicles_right: Optional[int] = Field(default=None, ge=0, le=100)
    follicles_per_section_left: Optional[int] = Field(default=None, ge=0, le=60)
    follicles_per_section_right: Optional[int] = Field(default=None, ge=0, le=60)
    volume_left_ml: Optional[float] = Field(default=None, ge=0, le=60)
    volume_right_ml: Optional[float] = Field(default=None, ge=0, le=60)
    scan_route: Optional[Literal["transvaginal", "transabdominal"]] = None


@router.post("/{uid}/pcos/report")
def pcos_report(uid: str, r: ReportIn):
    """Numbers typed from the radiologist's report, checked against the guideline thresholds."""
    u = _user(uid)
    env = explain_report(user_id=uid, age=u["age"], age_at_first_period=u["age_at_first_period"],
                         reproductive_state=u["reproductive_state"] or "cycle_tracking", **r.model_dump())
    if env["status"] == "success": db.add_scan(uid, date.today(), "report", to_ultrasound_envelope(env))
    return env


@router.get("/{uid}/pcos/summary")
def pcos_summary(uid: str):
    """2023 guideline three-feature summary from everything saved: cycle log, latest screen answers, latest scan or report
    (a radiologist's report is preferred over the image check when both exist)."""
    u = _user(uid); sc = db.get_screens(uid); scans = db.get_scans(uid)
    rep = [s for s in scans if s["source"] == "report"]; img = [s for s in scans if s["source"] == "image"]
    us = (rep or img or [None])[-1]
    periods = db.get_periods(uid)
    out = summarise(uid, menstrual_envelope=_cycle(u) if periods else None,
                    pcos_answers=sc[-1]["answers"] if sc else {}, ultrasound_envelope=us["envelope"] if us else None,
                    age=u["age"], age_at_first_period=u["age_at_first_period"],
                    reproductive_state=u["reproductive_state"] or "cycle_tracking")
    out["inputs_used"] = dict(periods_logged=len(periods), latest_screen=sc[-1]["screened_on"] if sc else None,
                              ultrasound_source=us["source"] if us else None)
    return out


# ---------------- diagnosed mode: lifestyle ----------------
@router.post("/{uid}/lifestyle")
def add_lifestyle_day(uid: str, e: LifestyleDay):
    _user(uid); db.add_lifestyle_day(uid, e.day, e.model_dump())
    if e.period_started: db.add_periods(uid, [e.day])
    return dict(saved=str(e.day))


@router.get("/{uid}/lifestyle/log")
def lifestyle_log(uid: str):
    _user(uid); return db.get_lifestyle_days(uid)


@router.get("/{uid}/lifestyle/trends")
def lifestyle_trends(uid: str):
    u = _user(uid)
    return analyse_log(db.get_lifestyle_days(uid), age=u["age"], goal=u["goal"] or "health")


@router.get("/{uid}/lifestyle/recommendations")
def lifestyle_recommendations(uid: str):
    """Personalised from the profile, the latest PCOS screen and the last complete week of the lifestyle log."""
    u = _user(uid); sc = db.get_screens(uid)
    tr = analyse_log(db.get_lifestyle_days(uid), age=u["age"], goal=u["goal"] or "health")
    recent = None
    done = [w for w in tr.get("weeks", []) if w["week_start"] < date.today() - timedelta(days=date.today().weekday())]
    if done:
        w = done[-1]
        recent = dict(moderate_min=w.get("active_min"), vigorous_min=0, strength_days=w.get("strength_days"))
    log_sym = []
    for w in tr.get("weeks", [])[-2:]:
        if (w.get("mood_low") or 0) >= 5: log_sym.append("low_mood")
        if (w.get("fatigue") or 0) >= 5: log_sym.append("fatigue")
    answers = dict(sc[-1]["answers"]) if sc else {}
    symptoms = {**{k: v for k, v in answers.items() if v}, **{k: True for k in log_sym}}
    return recommend_lifestyle(age=u["age"], diagnosed=bool(u["diagnosed_pcos"]), goal=u["goal"] or "health",
                               risk_band=sc[-1]["risk_band"] if sc else None, symptoms=symptoms, recent=recent,
                               diet_preference=u["diet_preference"])


# ---------------- demo data ----------------
@router.post("/{uid}/demo-data")
def demo_data(uid: str, weeks: int = 8, irregular: bool = True):
    """Fills a demo profile with realistic made-up entries: about 7 months of periods, a symptom log and `weeks` weeks of
    lifestyle log with gradually improving habits. For demonstrations only."""
    _user(uid); r = random.Random(7); today = date.today()
    d, starts = today - timedelta(days=210), []
    while d < today - timedelta(days=3):
        starts.append(d); d += timedelta(days=r.choice([33, 38, 45, 29, 52, 36]) if irregular else r.choice([27, 28, 29, 30]))
    db.add_periods(uid, starts)
    for s in starts[-3:]:
        for k in range(5):
            db.add_symptom_day(uid, s + timedelta(days=k), dict(flow=["heavy", "medium", "medium", "light", "spotting"][k],
                               pain=max(0, 7 - k * 2), symptoms=["cramps", "fatigue"] if k < 2 else [],
                               sleep_hours=6.5 + r.random(), stress=r.randint(3, 7), exercise_minutes=r.choice([0, 15, 30])))
    first = today - timedelta(weeks=weeks)
    for i in range((today - first).days):
        day = first + timedelta(days=i); prog = i / max(1, (today - first).days)
        if r.random() < 0.8:
            db.add_lifestyle_day(uid, day, dict(
                moderate_min=int(max(0, r.gauss(12 + 30 * prog, 8))), vigorous_min=int(max(0, r.gauss(2 + 8 * prog, 4))),
                strength=r.random() < 0.15 + 0.25 * prog, sleep_hours=round(6.2 + 1.0 * prog + r.gauss(0, 0.4), 1),
                weight_kg=round(68.5 - 2.0 * prog + r.gauss(0, 0.3), 1), waist_cm=round(84 - 2.5 * prog + r.gauss(0, 0.4), 1),
                acne=max(0, min(10, round(6 - 2.5 * prog + r.gauss(0, 0.8)))),
                hair_growth=max(0, min(10, round(5 + r.gauss(0, 0.6)))),
                mood_low=max(0, min(10, round(5 - 2 * prog + r.gauss(0, 1)))),
                fatigue=max(0, min(10, round(6 - 2.5 * prog + r.gauss(0, 1)))),
                cravings=max(0, min(10, round(7 - 3 * prog + r.gauss(0, 1))))))
    return get_user(uid)
