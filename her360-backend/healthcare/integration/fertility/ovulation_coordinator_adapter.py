"""
HER360 Fertility - adapter to the Healthcare Coordinator's common result format (DRAFT v0.1)

Converts the Ovulation Predictor's response envelope into the shared format described in the
Healthcare Module integration design (submodule / assessment / confidence / contributing_factors /
flags / recommendations / timestamp).

DRAFT: field names follow the integration design document plus the points agreed with the
Menstrual/PCOS teammate (confidence_label instead of a numeric confidence; risk_band is PCOS-only).
When the teammate sends the exact fields, only the mapping tables in this file need to change.

Privacy rule: for a paused user the output contains NO reason (nothing about pregnancy, loss or postpartum).
"""
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.1"

ASSESSMENT_BY_STATUS = {
    "success": "ovulation_estimate_available",
    "insufficient_data": "insufficient_history",
    "paused": "paused",
    "error": "error",
}

# Warning codes that become flags (lower-case). ESTIMATE_ONLY becomes a limitation instead.
FLAG_CODES = {
    "HIGH_CYCLE_VARIATION", "LIMITED_HISTORY", "OUTSIDE_TRAINING_RANGE", "IRREGULAR_CYCLES_REPORTED",
    "MENSTRUAL_HISTORY_UNRELIABLE", "PCOS_NOT_MODELLED", "INSUFFICIENT_HISTORY", "IMPLAUSIBLE_LENGTH_IGNORED",
    "PAUSED", "INVALID_INPUT", "FUTURE_PERIOD_DATE",
}

ESTIMATE_LIMITATION = "Estimate only: not proof of ovulation and not contraception."


class CoordinatorResult(BaseModel):
    submodule: Literal["Fertility"] = "Fertility"
    assessment: Literal["ovulation_estimate_available", "insufficient_history", "paused", "error"]
    confidence_label: Optional[Literal["low", "moderate", "high"]] = None
    contributing_factors: List[str] = Field(default_factory=list)
    flags: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)   # none yet: no reviewed Fertility content exists
    limitations: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)      # PROPOSED extra field: the estimate itself
    timestamp: str                                             # date, as in the design document
    generated_at: str
    source: Dict[str, Any] = Field(default_factory=dict)


def to_coordinator_format(envelope: Dict[str, Any]) -> Dict[str, Any]:
    """envelope: the dict returned by predict_ovulation(). Returns the Coordinator-format dict."""
    status = envelope["status"]
    result = envelope.get("result") or {}
    codes = [w["code"] for w in envelope.get("warnings", [])]
    generated_at = envelope["generated_at"]

    out = CoordinatorResult(
        assessment=ASSESSMENT_BY_STATUS[status],
        confidence_label=result.get("confidence_label") if status == "success" else None,
        contributing_factors=["previous_cycle_lengths"] if status == "success" else [],
        flags=[c.lower() for c in codes if c in FLAG_CODES],
        recommendations=[],
        limitations=[ESTIMATE_LIMITATION] if status == "success" else [],
        details=(
            {k: result.get(k) for k in (
                "estimated_ovulation_day", "estimated_ovulation_date", "range_start_day", "range_end_day",
                "range_start_date", "range_end_date", "missing_inputs")}
            if status == "success" else {}
        ),
        timestamp=generated_at[:10],
        generated_at=generated_at,
        source={"feature": envelope.get("feature"), "model_version": result.get("model_version"),
                "envelope_version": envelope.get("version"), "contract_version": CONTRACT_VERSION},
    )
    return out.model_dump(mode="json")
