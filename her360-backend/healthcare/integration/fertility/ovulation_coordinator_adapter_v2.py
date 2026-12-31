"""
HER360 Fertility - Coordinator Adapter (v2)

Maps v2 confidence-gated ovulation envelopes into the shared Healthcare Coordinator format.
"""
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.2"

ASSESSMENT_BY_STATUS = {
    "success": "ovulation_estimate_available",
    "abstained": "ovulation_prediction_abstained",
    "insufficient_data": "insufficient_history",
    "paused": "paused",
    "error": "error",
}

FLAG_CODES = {
    "HIGH_CYCLE_VARIATION",
    "LIMITED_HISTORY",
    "OUTSIDE_TRAINING_RANGE",
    "IRREGULAR_CYCLES_REPORTED",
    "MENSTRUAL_HISTORY_UNRELIABLE",
    "PCOS_NOT_MODELLED",
    "ABSTAINED_HIGH_UNCERTAINTY",
    "INSUFFICIENT_HISTORY",
    "IMPLAUSIBLE_LENGTH_IGNORED",
    "SIGNS_DISAGREE",
    "PCOS_SIGNS_LESS_RELIABLE",
    "WINDOW_PASSED",
    "PAUSED",
    "INVALID_INPUT",
    "FUTURE_PERIOD_DATE",
}

ESTIMATE_LIMITATION = (
    "Estimate only: not proof of ovulation, not a PCOS diagnosis, and not contraception."
)


class CoordinatorResultV2(BaseModel):
    submodule: Literal["Fertility"] = "Fertility"
    assessment: Literal[
        "ovulation_estimate_available",
        "ovulation_prediction_abstained",
        "insufficient_history",
        "paused",
        "error",
    ]
    confidence_label: Optional[Literal["low", "moderate", "high"]] = None
    contributing_factors: List[str] = Field(default_factory=list)
    flags: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str
    generated_at: str
    source: Dict[str, Any] = Field(default_factory=dict)


def to_coordinator_format_v2(envelope: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a v2 ovulation envelope dict into the coordinator result dict."""
    status = envelope["status"]
    result = envelope.get("result") or {}
    codes = [w["code"] for w in envelope.get("warnings", [])]
    generated_at = envelope["generated_at"]

    recs: List[str] = []
    if status == "abstained":
        recs.append(
            "Log LH surge, cervical mucus, or BBT observations if tracking, or consult a clinician for irregular cycles."
        )

    factors: List[str] = []
    if status == "success":
        if result.get("cycle_type_used") != "observed_signs":
            factors.append("previous_cycle_lengths")
        factors.extend(result.get("signals_used") or [])

    details: Dict[str, Any] = {}
    if status == "success":
        details = {
            k: result.get(k)
            for k in (
                "estimated_ovulation_day",
                "estimated_ovulation_date",
                "range_start_day",
                "range_end_day",
                "range_start_date",
                "range_end_date",
                "window_widened",
                "window_passed",
                "signals_used",
                "cycle_type_used",
                "missing_inputs",
            )
        }
    elif status == "abstained":
        details = {
            "cycle_type_used": result.get("cycle_type_used"),
            "missing_inputs": result.get("missing_inputs") or [],
        }

    out = CoordinatorResultV2(
        assessment=ASSESSMENT_BY_STATUS[status],
        confidence_label=result.get("confidence_label") if status == "success" else None,
        contributing_factors=factors,
        flags=[c.lower() for c in codes if c in FLAG_CODES],
        recommendations=recs,
        limitations=[ESTIMATE_LIMITATION] if status in {"success", "abstained"} else [],
        details=details,
        timestamp=generated_at[:10],
        generated_at=generated_at,
        source={
            "feature": envelope.get("feature"),
            "model_version": result.get("model_version"),
            "envelope_version": envelope.get("version"),
            "contract_version": CONTRACT_VERSION,
        },
    )
    return out.model_dump(mode="json")
