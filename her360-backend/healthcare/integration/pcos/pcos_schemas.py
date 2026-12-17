"""
HER360 PCOS: input/output contracts (v1). Same envelope as Fertility and Menstrual.

risk_band (low / moderate / higher) is RISK. confidence_label is how complete the answers were.
They are separate fields on purpose. The probability behind the band is never returned: it comes from a
hospital sample where 32.7% have PCOS, so the number would mislead real-world users.
"""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

ReproductiveState = Literal["cycle_tracking", "active_pregnancy", "loss_confirmed", "postpartum", "unknown", "paused"]


class PcosRequest(BaseModel):
    user_id: str = Field(min_length=1)
    age: Optional[int] = Field(default=None, ge=10, le=60)
    # self-reported yes/no answers; None = not answered
    irregular_cycles: Optional[bool] = None
    weight_gain: Optional[bool] = None
    excess_hair_growth: Optional[bool] = None
    skin_darkening: Optional[bool] = None
    pimples: Optional[bool] = None
    # from the Menstrual module (PCOS-guideline definition), when the user tracks cycles;
    # 'regular' / 'irregular' override the irregular_cycles answer
    logged_cycle_pattern: Optional[Literal["regular", "irregular", "insufficient_history", "not_assessable_first_year"]] = None
    reproductive_state: ReproductiveState = "cycle_tracking"


class Warning_(BaseModel):
    code: str
    message: str


class PcosResult(BaseModel):
    risk_band: Optional[Literal["low", "moderate", "higher"]] = None
    main_reasons_raising: List[str] = Field(default_factory=list)
    main_reasons_lowering: List[str] = Field(default_factory=list)
    suggest_doctor: bool = False
    unanswered: List[str] = Field(default_factory=list)
    possible_bands: List[Literal["low", "moderate", "higher"]] = Field(default_factory=list)   # when not yet settled
    irregular_cycles_source: Optional[Literal["cycle_log", "self_report", "missing"]] = None
    confidence_label: Optional[Literal["moderate", "low"]] = None
    model_version: Optional[str] = None


class Envelope(BaseModel):
    user_id: Optional[str] = None
    feature: str = "pcos_screening"
    status: Literal["success", "insufficient_data", "error", "paused"]
    data_quality: Literal["sufficient", "limited", "insufficient", "not_applicable"]
    result: PcosResult = Field(default_factory=PcosResult)
    warnings: List[Warning_] = Field(default_factory=list)
    generated_at: str
    version: str = "v1"
