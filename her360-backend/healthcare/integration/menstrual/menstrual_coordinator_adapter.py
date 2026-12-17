"""
HER360 Menstrual: adapters (DRAFT v0.1)

1. to_coordinator_format(): Menstrual envelope -> the Coordinator's common result format, same fields as
   integration/fertility/ovulation_coordinator_adapter.py.
2. to_fertility_inputs(): Menstrual envelope -> the fields Fertility's OvulationRequest marks as MOCK
   (last_period_date, previous_cycle_lengths, cycle_regularity, menstrual_history_reliable).
3. to_pcos_inputs(): the PCOS-guideline cycle pattern PCOS reads in place of asking "are your periods irregular?".
   (Not the FIGO label: the PCOS guideline defines irregular cycles differently.)

Privacy rule: for a paused user nothing about cycles is passed on, and no reason is given.
"""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.1"

ASSESSMENT_BY_STATUS = {
    "success": "cycle_estimate_available",
    "insufficient_data": "insufficient_history",
    "paused": "paused",
    "error": "error",
}
FLAG_CODES = {
    "VARIATION_ABOVE_FIGO", "FREQUENT", "INFREQUENT", "SOME_CYCLES_SHORT", "SOME_CYCLES_LONG",
    "NO_PERIOD_90_DAYS", "LATER_THAN_EXPECTED_RANGE", "NO_RELIABLE_ESTIMATE", "LIMITED_HISTORY",
    "ADOLESCENT_NORMS_UNVALIDATED", "IMPLAUSIBLE_LENGTH_IGNORED", "PAUSED", "INVALID_INPUT", "FUTURE_PERIOD_DATE",
}
ESTIMATE_LIMITATION = "Estimate range only, built from the user's own log; not medical advice."


class CoordinatorResult(BaseModel):
    submodule: Literal["Menstrual"] = "Menstrual"
    assessment: Literal["cycle_estimate_available", "insufficient_history", "paused", "error"]
    confidence_label: Optional[Literal["low", "moderate", "high"]] = None
    contributing_factors: List[str] = Field(default_factory=list)
    flags: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)   # template keys only, wording is reviewed elsewhere
    limitations: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str
    generated_at: str
    source: Dict[str, Any] = Field(default_factory=dict)


def to_coordinator_format(envelope: Dict[str, Any]) -> Dict[str, Any]:
    status = envelope["status"]
    r = envelope.get("result") or {}
    codes = [w["code"] for w in envelope.get("warnings", [])]
    paused = status == "paused"
    recs = []
    if "NO_PERIOD_90_DAYS" in codes or r.get("cycle_regularity") == "irregular":
        recs.append("consider_medical_consultation_cycles")       # key into the reviewed template library
    out = CoordinatorResult(
        assessment=ASSESSMENT_BY_STATUS[status],
        confidence_label=r.get("confidence_label") if status == "success" else None,
        contributing_factors=[] if paused else ["logged_period_dates"],
        flags=[c.lower() for c in codes if c in FLAG_CODES],
        recommendations=[] if paused else recs,
        limitations=[ESTIMATE_LIMITATION] if status == "success" else [],
        details={} if paused else {k: r.get(k) for k in (
            "cycle_regularity", "regularity_flags", "menstrual_history_reliable", "predicted_cycle_length_days",
            "range_low_days", "range_high_days", "next_start_low", "next_start_high", "days_since_last_period")},
        timestamp=envelope["generated_at"][:10], generated_at=envelope["generated_at"],
        source={"feature": envelope.get("feature"), "model_version": r.get("model_version"),
                "envelope_version": envelope.get("version"), "contract_version": CONTRACT_VERSION},
    )
    return out.model_dump(mode="json")


def to_fertility_inputs(envelope: Dict[str, Any], reproductive_state: str = "cycle_tracking") -> Dict[str, Any]:
    """Fields for Fertility's OvulationRequest. Paused -> only the state is passed on."""
    if envelope["status"] == "paused":
        return {"reproductive_state": "paused"}
    r = envelope.get("result") or {}
    return {
        "last_period_date": r.get("last_period_date"),
        "previous_cycle_lengths": r.get("previous_cycle_lengths", []),   # chronological, most recent last
        "cycle_regularity": r.get("cycle_regularity"),
        "menstrual_history_reliable": r.get("menstrual_history_reliable"),
        "reproductive_state": reproductive_state,
    }


def to_pcos_inputs(envelope: Dict[str, Any]) -> Dict[str, Any]:
    """What PCOS reads from Menstrual. Never includes a PCOS diagnosis: that only comes from the user."""
    if envelope["status"] == "paused":
        return {"reproductive_state": "paused"}
    return {"logged_cycle_pattern": (envelope.get("result") or {}).get("pcos_cycle_pattern")}
