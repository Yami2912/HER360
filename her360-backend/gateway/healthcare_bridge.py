"""HER360 Healthcare bridge: passes data between Menstrual/PCOS (Gayatri) and Fertility/Mental Health (teammate).

Nothing inside either module is changed: this file only imports their public functions and connects them.

What flows where
  Menstrual  -> Fertility : last_period_date, previous_cycle_lengths (most recent last), cycle_regularity,
                            menstrual_history_reliable, reproductive_state     (menstrual adapter: to_fertility_inputs)
  Profile    -> Fertility : pcos_diagnosis_status = "confirmed" only if the USER said a doctor diagnosed PCOS
                            (hc_users.diagnosed_pcos); a PCOS screening band is never passed as a diagnosis
  Menstrual + Fertility -> everyone : cycle_day and cycle_phase (needed by Fertility's partner sharing
                            "cycle_updates" and by Mental Health's coordinator payloads; no module computed them)
  Sign log   -> Fertility : ovulation signs she logs (LH test, temperature rise, mucus peak) with their dates
  Profile    -> all       : reproductive_state, ONE value for every module (hc_users.reproductive_state)

Two gaps found while checking the contracts, handled here instead of editing the modules:
  1. Paused user: Menstrual passes on only {"reproductive_state": "paused"}, but Fertility needs a last_period_date to
     even read the request, so it answered "error / INVALID_INPUT". The bridge sends a placeholder date so Fertility's own
     paused branch answers ("paused", no reason). The placeholder is never used for any estimate.
  2. No period logged yet: same problem, Fertility answered "error". The bridge answers "insufficient_data" the same way.
"""
import importlib.util
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from gateway import config
from gateway.accounts import PROFILE_HOOKS, age_from_dob, current_user, engine, users
from sqlalchemy import select

import her360_db as hc_db                                          # Menstrual + PCOS storage
import menstrual_coordinator_adapter as m_adapter                   # Menstrual adapters (to_fertility_inputs, ...)
import ovulation_coordinator_adapter as ov_adapter_v1               # Fertility adapters
import ovulation_coordinator_adapter_v2 as ov_adapter_v2
import ovulation_service as ov_v1                                   # Fertility ovulation estimators
import ovulation_service_v2 as ov_v2
from healthcare_user_api import _cycle                               # Menstrual analysis of a stored user


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Mental Health's coordinator adapter lives in a folder with a hyphen (integration/mental-health), so load it by path
mh_adapter = _load("mh_coordinator_adapter", config.HEALTHCARE / "integration" / "mental-health" / "mental_health_coordinator_adapter.py")

STATES = ("cycle_tracking", "active_pregnancy", "loss_confirmed", "postpartum", "unknown", "paused")
PAUSED = {"active_pregnancy", "loss_confirmed", "postpartum", "paused"}
ASSUMED_BLEEDING_DAYS = 5


# ---------------- profile: one signup creates the Healthcare profile ----------------
def create_healthcare_profile(u):
    if not hc_db.get_user(u["id"]):
        hc_db.create_user(id=u["id"], name=u.get("name"), age=u.get("age"),
                          age_at_first_period=int(u["age_at_first_period"]) if u.get("age_at_first_period") else None)


PROFILE_HOOKS["healthcare"] = create_healthcare_profile


def _sync_age(uid):
    """Age is kept from the date of birth in the account, so it never goes stale in the Healthcare profile."""
    with engine.begin() as c:
        acc = c.execute(select(users).where(users.c.id == uid)).first()
    if acc is None:
        raise HTTPException(404, "account not found")
    hc = hc_db.get_user(uid)
    if hc is None:
        create_healthcare_profile(dict(acc._mapping, age=age_from_dob(acc.date_of_birth)))
        hc = hc_db.get_user(uid)
    a = age_from_dob(acc.date_of_birth)
    if a is not None and hc["age"] != a:
        hc_db.update_user(uid, age=a)
        hc = hc_db.get_user(uid)
    return hc


# ---------------- Menstrual -> Fertility ----------------
def fertility_payload(uid, hc, menstrual_env):
    state = hc["reproductive_state"] or "cycle_tracking"
    fin = m_adapter.to_fertility_inputs(menstrual_env, reproductive_state=state)
    payload = dict(user_id=uid, pcos_diagnosis_status="confirmed" if hc.get("diagnosed_pcos") else "unknown", **fin)
    if menstrual_env["status"] == "paused" or state in PAUSED:
        payload.update(reproductive_state="paused", last_period_date=date.today().isoformat())   # gap 1 (placeholder)
    elif not payload.get("last_period_date"):
        payload.update(last_period_date=date.today().isoformat(), previous_cycle_lengths=[])      # gap 2 (placeholder)
    else:
        payload.update(sign_dates(hc_db.get_signs(uid), date.fromisoformat(str(payload["last_period_date"]))))
    return payload


SIGN_FIELD = {"lh_positive": "lh_surge_date", "temperature_rise": "bbt_rise_date", "mucus_peak": "cervical_mucus_peak_date"}


def sign_dates(signs, last_period):
    """This cycle's signs as Fertility's dated inputs. A positive test on several days in a row counts from its first
    day; if a sign was logged at two separate times in the cycle, the later one is used."""
    out = {}
    for sign, field in SIGN_FIELD.items():
        days = sorted(s["day"] for s in signs if s["sign"] == sign and s["day"] >= last_period)
        if not days:
            continue
        k = len(days) - 1
        while sign == "lh_positive" and k > 0 and (days[k] - days[k - 1]).days == 1:
            k -= 1
        out[field] = days[k].isoformat()
    return out


def run_fertility(payload, version=None):
    version = version or config.FERTILITY_OVULATION_VERSION
    if version == "v1":
        payload = {k: v for k, v in payload.items() if k not in SIGN_FIELD.values()}               # v1 knows no signs
        env = ov_v1.predict_ovulation(payload)
        return env, ov_adapter_v1.to_coordinator_format(env)
    env = ov_v2.predict_ovulation_v2(payload)
    return env, ov_adapter_v2.to_coordinator_format_v2(env)


def cycle_context(menstrual_env, fertility_env):
    """cycle_day and cycle_phase for partner sharing and Mental Health. An estimate, and empty when paused."""
    if menstrual_env["status"] == "paused":
        return {}
    r = menstrual_env.get("result") or {}
    if r.get("days_since_last_period") is None:
        return {"cycle_day": None, "cycle_phase": "unknown", "phase_basis": "no_period_logged"}
    day = int(r["days_since_last_period"]) + 1
    fr = fertility_env.get("result") or {}
    if day <= ASSUMED_BLEEDING_DAYS:
        phase, basis = "menstrual", f"first {ASSUMED_BLEEDING_DAYS} days after the logged period start (bleeding days are not logged)"
    elif fertility_env["status"] == "success" and fr.get("range_start_day"):
        if day < fr["range_start_day"]:
            phase = "follicular"
        elif day <= fr["range_end_day"]:
            phase = "estimated_fertile_window"
        else:
            phase = "luteal"
        basis = "ovulation signs she logged" if fr.get("cycle_type_used") == "observed_signs" else "Fertility ovulation estimate range"
    else:
        phase, basis = "unknown", "no ovulation estimate (irregular or short history)"
    return {"cycle_day": day, "cycle_phase": phase, "phase_basis": basis, "is_estimate": True}


# ---------------- routes ----------------
router = APIRouter(prefix="/integrated", tags=["healthcare integration"])


class StateIn(BaseModel):
    reproductive_state: Literal["cycle_tracking", "active_pregnancy", "loss_confirmed", "postpartum", "unknown", "paused"]


@router.get("/me/cycle-overview")
def cycle_overview(uid: str = Depends(current_user), fertility_version: Optional[Literal["v1", "v2"]] = None):
    """Menstrual + Fertility for the logged-in user, from the period dates she logged once."""
    hc = _sync_age(uid)
    m_env = _cycle(hc)
    f_env, f_coord = run_fertility(fertility_payload(uid, hc, m_env), fertility_version)
    ctx = cycle_context(m_env, f_env)
    return {"user_id": uid, "menstrual": m_env, "fertility": f_env, "cycle_context": ctx,
            "coordinator": [m_adapter.to_coordinator_format(m_env), f_coord]}


class SignIn(BaseModel):
    day: date
    sign: Literal["lh_positive", "temperature_rise", "mucus_peak"]


@router.get("/me/fertility-signs")
def list_signs(uid: str = Depends(current_user)):
    """Ovulation signs she has logged, oldest first."""
    _sync_age(uid)
    return {"user_id": uid, "signs": hc_db.get_signs(uid)}


@router.post("/me/fertility-signs")
def add_sign(s: SignIn, uid: str = Depends(current_user)):
    """Log one ovulation sign for one day. Fertility then uses it instead of the calendar for this cycle."""
    _sync_age(uid)
    if s.day > date.today():
        raise HTTPException(422, "the day cannot be in the future")
    hc_db.add_sign(uid, s.day, s.sign)
    return {"user_id": uid, "signs": hc_db.get_signs(uid)}


@router.delete("/me/fertility-signs")
def remove_sign(day: date, sign: Literal["lh_positive", "temperature_rise", "mucus_peak"], uid: str = Depends(current_user)):
    _sync_age(uid)
    hc_db.delete_sign(uid, day, sign)
    return {"user_id": uid, "signs": hc_db.get_signs(uid)}


@router.get("/me/coordinator-payload")
def coordinator_payload(uid: str = Depends(current_user)):
    """Everything the HER360 Coordinator needs for Healthcare, in the shared format (coordinator-draft-0.1/0.2)."""
    hc = _sync_age(uid)
    over = cycle_overview(uid)
    out = list(over["coordinator"])
    screens = hc_db.get_screens(uid)
    if screens:
        import pcos_coordinator_adapter as p_adapter
        out.append(p_adapter.to_coordinator_format(screens[-1]["envelope"]))
    from app.database import SessionLocal                            # Fertility/Mental Health database session
    from app.models.mental_health import MentalHealthPlanRecord
    with SessionLocal() as s:
        plan = (s.query(MentalHealthPlanRecord).filter(MentalHealthPlanRecord.user_id == uid)
                .order_by(MentalHealthPlanRecord.id.desc()).first())
    if plan is not None:
        out.append(mh_adapter.to_coordinator_format(plan=plan.plan_payload,
                                                    generated_at=plan.created_at.isoformat()))
    return {"user_id": uid, "coordinator_compat": "coordinator-draft-0.1", "cycle_context": over["cycle_context"],
            "results": out}


@router.put("/me/reproductive-state")
def set_state(s: StateIn, uid: str = Depends(current_user)):
    """One reproductive state for every module. Paused states stop all cycle-based features at once."""
    _sync_age(uid)
    hc_db.update_user(uid, reproductive_state=s.reproductive_state)
    return {"user_id": uid, "reproductive_state": s.reproductive_state}
