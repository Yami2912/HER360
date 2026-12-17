"""
HER360 Menstrual: input/output contracts (v1)

Follows the same envelope as integration/fertility/ovulation_schemas.py so the Coordinator reads every
submodule the same way. Menstrual OWNS `cycle_regularity` (FIGO-based); Fertility and PCOS read it and
never redefine it.
"""
from datetime import date
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

# Shared with Fertility (same names, same meaning). Reasons are never returned for paused users.
ReproductiveState = Literal["cycle_tracking", "active_pregnancy", "loss_confirmed", "postpartum", "unknown", "paused"]
CycleRegularity = Literal["regular", "irregular", "insufficient_history"]
# PCOS-guideline cycle pattern: answers ONLY the PCOS screen's "irregular periods" question
PcosCyclePattern = Literal["regular", "irregular", "insufficient_history", "not_assessable_first_year"]


class MenstrualRequest(BaseModel):
    user_id: str = Field(min_length=1)
    period_start_dates: List[date] = Field(default_factory=list)   # first day of each logged period, any order
    age: Optional[int] = Field(default=None, ge=10, le=60)           # picks the FIGO regularity threshold
    age_at_first_period: Optional[int] = Field(default=None, ge=8, le=20)   # for the PCOS-guideline teen rules
    reproductive_state: ReproductiveState = "cycle_tracking"


SYMPTOMS = ["cramps", "fatigue", "headache", "bloating", "low_mood", "irritability", "acne", "breast_tenderness"]


class SymptomDay(BaseModel):
    """One day of the optional symptom and lifestyle log. Everything except the date is optional."""
    day: date
    flow: Optional[Literal["none", "spotting", "light", "medium", "heavy"]] = None
    pain: Optional[int] = Field(default=None, ge=0, le=10)              # 0 = none, 10 = worst imaginable
    symptoms: List[Literal["cramps", "fatigue", "headache", "bloating", "low_mood", "irritability", "acne",
                           "breast_tenderness"]] = Field(default_factory=list)
    sleep_hours: Optional[float] = Field(default=None, ge=0, le=16)
    stress: Optional[int] = Field(default=None, ge=0, le=10)
    exercise_minutes: Optional[int] = Field(default=None, ge=0, le=600)


class Warning_(BaseModel):
    code: str
    message: str


class MenstrualResult(BaseModel):
    # next-period estimate (never a single date)
    predicted_cycle_length_days: Optional[float] = None
    range_low_days: Optional[int] = None
    range_high_days: Optional[int] = None
    next_start_low: Optional[date] = None
    next_start_high: Optional[date] = None
    # what other submodules read
    cycle_regularity: Optional[CycleRegularity] = None
    regularity_flags: List[str] = Field(default_factory=list)          # e.g. variation_above_figo, frequent, infrequent
    pcos_cycle_pattern: Optional[PcosCyclePattern] = None              # read by PCOS only
    menstrual_history_reliable: Optional[bool] = None                  # False = the predictor refused (abstained)
    last_period_date: Optional[date] = None
    previous_cycle_lengths: List[int] = Field(default_factory=list)    # chronological, MOST RECENT LAST
    days_since_last_period: Optional[int] = None
    confidence_label: Optional[Literal["moderate", "low"]] = None      # rule-based word, NOT a percentage
    model_version: Optional[str] = None


class Envelope(BaseModel):
    user_id: Optional[str] = None
    feature: str = "menstrual_cycle"
    status: Literal["success", "insufficient_data", "error", "paused"]
    data_quality: Literal["sufficient", "limited", "insufficient", "not_applicable"]
    result: MenstrualResult = Field(default_factory=MenstrualResult)
    warnings: List[Warning_] = Field(default_factory=list)
    generated_at: str
    version: str = "v1"
