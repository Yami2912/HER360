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
    cycle_type_used: Literal["calendar_previous_cycles", "insufficient_history"] = "insufficient_history"
    confidence_label: Optional[Literal["moderate", "low"]] = None   # rule-based label, NOT a percentage
    missing_inputs: List[str] = Field(default_factory=list)
    model_version: Optional[str] = None
    # fertile_window_start / end intentionally omitted: still an open product decision.


class Envelope(BaseModel):
    user_id: Optional[str] = None
    feature: str = "ovulation_predictor"
    status: Literal["success", "insufficient_data", "error"]
    data_quality: Literal["sufficient", "limited", "insufficient"]
    result: OvulationResult = Field(default_factory=OvulationResult)
    warnings: List[Warning_] = Field(default_factory=list)
    generated_at: str
    version: str = "v1"
