"""
HER360 Fertility - Ovulation Predictor: input/output contracts (v2)

Extends v1 with optional physiological observations for irregular/PCOS cycles
and explicit abstention support when cycle variability or signal evidence is insufficient.
"""
from datetime import date
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class OvulationRequestV2(BaseModel):
    user_id: str = Field(min_length=1)
    last_period_date: date
    previous_cycle_lengths: List[int] = Field(default_factory=list)
    pcos_diagnosis_status: Optional[Literal["confirmed", "not_diagnosed", "unknown"]] = None
    reproductive_state: Literal[
        "cycle_tracking", "active_pregnancy", "loss_confirmed", "postpartum", "unknown", "paused"
    ] = "cycle_tracking"
    cycle_regularity: Optional[Literal["regular", "irregular", "insufficient_history"]] = None
    menstrual_history_reliable: Optional[bool] = None

    # Optional physiological / biomarker signals for irregular or PCOS cycles
    bbt_rise_detected: Optional[bool] = None
    lh_surge_positive: Optional[bool] = None
    cervical_mucus_peak: Optional[bool] = None

    # The same signs with the day they were seen. A dated sign sets the window; an undated flag only unlocks the calendar.
    lh_surge_date: Optional[date] = None             # first day of a positive ovulation (LH) test
    bbt_rise_date: Optional[date] = None             # first day the morning temperature stayed higher
    cervical_mucus_peak_date: Optional[date] = None  # last day of clear, stretchy mucus


class WarningV2(BaseModel):
    code: str
    message: str


class OvulationResultV2(BaseModel):
    estimated_ovulation_day: Optional[int] = None
    estimated_ovulation_date: Optional[date] = None
    range_start_day: Optional[int] = None
    range_end_day: Optional[int] = None
    range_start_date: Optional[date] = None
    range_end_date: Optional[date] = None
    window_widened: bool = False
    window_passed: Optional[bool] = None
    signals_used: List[str] = Field(default_factory=list)
    cycle_type_used: Literal[
        "calendar_previous_cycles",
        "multi_signal_widened_window",
        "observed_signs",
        "insufficient_history",
        "abstained_high_uncertainty",
        "not_applicable",
    ] = "insufficient_history"
    confidence_label: Optional[Literal["moderate", "low"]] = None
    missing_inputs: List[str] = Field(default_factory=list)
    model_version: Optional[str] = None


class EnvelopeV2(BaseModel):
    user_id: Optional[str] = None
    feature: str = "ovulation_predictor"
    status: Literal["success", "insufficient_data", "abstained", "error", "paused"]
    data_quality: Literal["sufficient", "limited", "insufficient", "not_applicable"]
    result: OvulationResultV2 = Field(default_factory=OvulationResultV2)
    warnings: List[WarningV2] = Field(default_factory=list)
    generated_at: str
    version: str = "v2"
