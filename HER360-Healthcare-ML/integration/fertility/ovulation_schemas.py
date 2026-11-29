"""
HER360 Fertility - Ovulation Predictor: input/output contracts (v1)

IMPORTANT: the Menstrual / PCOS contract is NOT yet agreed with the teammate.
Everything marked MOCK below (field names, list ordering, pcos enum) is an
assumption to be confirmed. Until then, payloads built from these schemas are mock data.
"""
from datetime import date
from typing import List, Optional, Literal
from pydantic import BaseModel, Field


class OvulationRequest(BaseModel):
    user_id: str = Field(min_length=1)
    last_period_date: date                                   # first day of the latest period (MOCK: from Menstrual module)
    previous_cycle_lengths: List[int] = Field(default_factory=list)
    # MOCK ordering assumption: chronological, MOST RECENT LAST. Confirm with teammate.
    pcos_diagnosis_status: Optional[Literal["confirmed", "not_diagnosed", "unknown"]] = None
    # MOCK enum. A confirmed diagnosis must stay distinct from any predicted PCOS risk.
    reproductive_state: Literal["cycle_tracking", "active_pregnancy", "loss_confirmed", "postpartum", "unknown", "paused"] = "cycle_tracking"
    # PROPOSED shared enum (to agree with teammate). loss_confirmed is only ever set by the user's explicit confirmation.
    cycle_regularity: Optional[Literal["regular", "irregular", "insufficient_history"]] = None
    # MOCK: owned by the Menstrual module (FIGO-based). Fertility reads it and never redefines it.
    menstrual_history_reliable: Optional[bool] = None
    # MOCK: False when the Menstrual module says the history is not reliable enough to predict from.


class Warning_(BaseModel):
    code: str
    message: str


class OvulationResult(BaseModel):
    estimated_ovulation_day: Optional[int] = None            # cycle day (day 1 = first day of period)
    estimated_ovulation_date: Optional[date] = None
    range_start_day: Optional[int] = None
    range_end_day: Optional[int] = None
    range_start_date: Optional[date] = None
    range_end_date: Optional[date] = None
    cycle_type_used: Literal["calendar_previous_cycles", "insufficient_history", "not_applicable"] = "insufficient_history"
    confidence_label: Optional[Literal["moderate", "low"]] = None   # rule-based label, NOT a percentage
    missing_inputs: List[str] = Field(default_factory=list)
    model_version: Optional[str] = None
    # fertile_window_start / end intentionally omitted: still an open product decision.


class Envelope(BaseModel):
    user_id: Optional[str] = None
    feature: str = "ovulation_predictor"
    status: Literal["success", "insufficient_data", "error", "paused"]
    data_quality: Literal["sufficient", "limited", "insufficient", "not_applicable"]
    result: OvulationResult = Field(default_factory=OvulationResult)
    warnings: List[Warning_] = Field(default_factory=list)
    generated_at: str
    version: str = "v1"
