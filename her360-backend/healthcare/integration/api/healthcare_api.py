"""
HER360 Healthcare API: Menstrual + PCOS (questionnaire, ultrasound, three-feature summary). FastAPI router (v1).

The team backend adds it with two lines:
    from healthcare_api import router
    app.include_router(router)            # every route is under /healthcare
Run alone for a demo:  uvicorn healthcare_app:app --reload   (from integration/api)

Every route returns the shared HER360 envelope (status, data_quality, result, warnings), so the Coordinator and the
Flutter app read all submodules the same way. Nothing is stored here: the backend saves what it needs in PostgreSQL.
"""
import json
import pathlib
import sys
from datetime import date
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, Field

ROOT = pathlib.Path(__file__).resolve().parents[2]
for sub in ("models/menstrual", "models/pcos", "models/pcos_ultrasound", "integration/menstrual", "integration/pcos",
            "integration/services"):
    sys.path.insert(0, str(ROOT / sub))

import menstrual_coordinator_adapter as m_adapter          # noqa: E402
import pcos_coordinator_adapter as p_adapter               # noqa: E402
from menstrual_guidance import build_guidance              # noqa: E402
from menstrual_schemas import MenstrualRequest, SymptomDay  # noqa: E402
from menstrual_service import analyse_cycles               # noqa: E402
from pcos_adaptive import next_question                    # noqa: E402
from pcos_management import build_plan                     # noqa: E402
from pcos_monitoring import track                          # noqa: E402
from pcos_schemas import PcosRequest                       # noqa: E402
from pcos_service import screen_pcos                       # noqa: E402
from pcos_summary import summarise                         # noqa: E402
from symptom_analysis import analyse_symptoms              # noqa: E402
from us_service import analyse_scan, load_model            # noqa: E402
from pcos_report_explainer import explain_report           # noqa: E402
from pcos_lifestyle import recommend as recommend_lifestyle  # noqa: E402
from pcos_tracking import analyse_log                      # noqa: E402
from gynae_finder import find_nearby                       # noqa: E402

PCOS_MODEL = json.loads((ROOT / "models" / "pcos" / "pcos_model.json").read_text())
router = APIRouter(prefix="/healthcare", tags=["healthcare"])
State = Literal["cycle_tracking", "active_pregnancy", "loss_confirmed", "postpartum", "unknown", "paused"]


class MenstrualAnalyseRequest(MenstrualRequest):
    symptom_days: List[SymptomDay] = Field(default_factory=list)
    period_pain: Optional[Literal["none", "mild", "moderate", "severe"]] = None


class NextQuestionRequest(BaseModel):
    age: Optional[int] = Field(default=None, ge=10, le=60)
    answers: Dict[str, Optional[bool]] = Field(default_factory=dict)


class Screen(BaseModel):
    screened_on: date
    answers: Dict[str, Optional[bool]] = Field(default_factory=dict)
    risk_band: Optional[Literal["low", "moderate", "higher"]] = None


class TrackRequest(BaseModel):
    history: List[Screen] = Field(default_factory=list)


class SummaryRequest(BaseModel):
    user_id: str = Field(min_length=1)
    age: Optional[int] = Field(default=None, ge=10, le=60)
    age_at_first_period: Optional[int] = Field(default=None, ge=8, le=20)
    reproductive_state: State = "cycle_tracking"
    period_start_dates: List[date] = Field(default_factory=list)
    pcos_answers: Dict[str, Optional[bool]] = Field(default_factory=dict)
    ultrasound_envelope: Optional[dict] = None       # what /pcos/scan returned, if the user uploaded a scan


class ReportRequest(BaseModel):
    user_id: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=10, le=60)
    age_at_first_period: Optional[int] = Field(default=None, ge=8, le=20)
    follicles_left: Optional[int] = Field(default=None, ge=0, le=100)
    follicles_right: Optional[int] = Field(default=None, ge=0, le=100)
    follicles_per_section_left: Optional[int] = Field(default=None, ge=0, le=60)
    follicles_per_section_right: Optional[int] = Field(default=None, ge=0, le=60)
    volume_left_ml: Optional[float] = Field(default=None, ge=0, le=60)
    volume_right_ml: Optional[float] = Field(default=None, ge=0, le=60)
    scan_route: Optional[Literal["transvaginal", "transabdominal"]] = None
    reproductive_state: State = "cycle_tracking"


Goal = Literal["health", "weight_loss", "prevent_regain"]


class LifestyleRequest(BaseModel):
    age: Optional[int] = Field(default=None, ge=10, le=60)
    diagnosed: bool = False
    goal: Goal = "health"
    risk_band: Optional[Literal["low", "moderate", "higher"]] = None
    symptoms: Dict[str, Optional[bool]] = Field(default_factory=dict)
    recent: Optional[Dict[str, Optional[float]]] = None       # weekly averages: moderate_min, vigorous_min, strength_days
    diet_preference: Optional[str] = None


class LifestyleDay(BaseModel):
    day: date
    moderate_min: Optional[int] = Field(default=None, ge=0, le=600)
    vigorous_min: Optional[int] = Field(default=None, ge=0, le=600)
    strength: Optional[bool] = None
    sleep_hours: Optional[float] = Field(default=None, ge=0, le=16)
    weight_kg: Optional[float] = Field(default=None, ge=25, le=250)
    waist_cm: Optional[float] = Field(default=None, ge=40, le=200)
    acne: Optional[int] = Field(default=None, ge=0, le=10)
    hair_growth: Optional[int] = Field(default=None, ge=0, le=10)
    mood_low: Optional[int] = Field(default=None, ge=0, le=10)
    fatigue: Optional[int] = Field(default=None, ge=0, le=10)
    cravings: Optional[int] = Field(default=None, ge=0, le=10)
    period_started: Optional[bool] = None
    note: Optional[str] = Field(default=None, max_length=300)


class TrendsRequest(BaseModel):
    age: Optional[int] = Field(default=None, ge=10, le=60)
    goal: Goal = "health"
    entries: List[LifestyleDay] = Field(default_factory=list)


@router.get("/health")
def health():
    return dict(status="ok", ultrasound_model_loaded=load_model() is not None,
                pcos_model=PCOS_MODEL.get("model_version"))


@router.post("/menstrual/analyse")
def menstrual_analyse(req: MenstrualAnalyseRequest):
    payload = req.model_dump(exclude={"symptom_days", "period_pain"})
    cycle = analyse_cycles(payload)
    symptoms = analyse_symptoms(req.period_start_dates, req.symptom_days) if req.symptom_days else None
    guidance = build_guidance(cycle, age=req.age, period_pain=req.period_pain, symptom_summary=symptoms)
    return dict(cycle=cycle, symptoms=symptoms, guidance=guidance,
                coordinator=m_adapter.to_coordinator_format(cycle), for_pcos=m_adapter.to_pcos_inputs(cycle))


@router.post("/pcos/screen")
def pcos_screen(req: PcosRequest):
    env = screen_pcos(req.model_dump())
    return dict(screen=env, plan=build_plan(env, age=req.age), coordinator=p_adapter.to_coordinator_format(env))


@router.post("/pcos/next-question")
def pcos_next_question(req: NextQuestionRequest):
    q, band = next_question(PCOS_MODEL, req.age, req.answers)
    return dict(next_question=q, band_settled=band)


@router.post("/pcos/track")
def pcos_track(req: TrackRequest):
    return track([s.model_dump() for s in req.history])


@router.post("/pcos/scan")
async def pcos_scan(file: UploadFile = File(...), user_id: str = Form(...), age: Optional[int] = Form(None),
                    age_at_first_period: Optional[int] = Form(None), reproductive_state: State = Form("cycle_tracking")):
    data = await file.read()
    return analyse_scan(data, user_id, age=age, age_at_first_period=age_at_first_period,
                        reproductive_state=reproductive_state)


@router.post("/pcos/summary")
def pcos_summary(req: SummaryRequest):
    menstrual = analyse_cycles(dict(user_id=req.user_id, period_start_dates=req.period_start_dates, age=req.age,
                                    age_at_first_period=req.age_at_first_period,
                                    reproductive_state=req.reproductive_state)) if req.period_start_dates else None
    return summarise(req.user_id, menstrual_envelope=menstrual, pcos_answers=req.pcos_answers,
                     ultrasound_envelope=req.ultrasound_envelope, age=req.age,
                     age_at_first_period=req.age_at_first_period, reproductive_state=req.reproductive_state)


@router.post("/pcos/report-explain")
def pcos_report_explain(req: ReportRequest):
    """Explain the numbers from a radiologist's ultrasound report against the 2023 guideline PCOM thresholds."""
    return explain_report(**req.model_dump())


@router.post("/pcos/lifestyle")
def pcos_lifestyle(req: LifestyleRequest):
    """Diet, exercise and wellbeing recommendations, guideline-cited, personalised."""
    return recommend_lifestyle(**req.model_dump())


@router.post("/pcos/lifestyle-trends")
def pcos_lifestyle_trends(req: TrendsRequest):
    """Weekly trends from a lifestyle log (diagnosed mode), sent in full with the request."""
    return analyse_log([e.model_dump() for e in req.entries], age=req.age, goal=req.goal)


@router.get("/gynae/nearby")
def gynae_nearby(lat: Optional[float] = None, lon: Optional[float] = None, place: Optional[str] = None,
                 radius_km: float = 5):
    """Gynaecologists and women's clinics near a point or a typed place (OpenStreetMap), plus a Google Maps link."""
    return find_nearby(lat=lat, lon=lon, place=place, radius_km=min(max(radius_km, 1), 25))
