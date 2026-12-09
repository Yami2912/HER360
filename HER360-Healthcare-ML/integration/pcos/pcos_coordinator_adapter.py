"""
HER360 PCOS: adapter to the Coordinator's common result format (DRAFT v0.1).

Assessment names describe what the screen found without alarming wording:
  higher   -> elevated_screening_risk   (catches about 85% of PCOS cases; about 23% of healthy women land here)
  moderate -> some_features_present     (about 66% of healthy women land at moderate or above: NOT a warning)
  low      -> few_features_present
The predicted risk is never mapped into pcos_diagnosis_status for Fertility: only a diagnosis the user
confirms may set that.
"""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.1"
ASSESSMENT_BY_BAND = {"higher": "elevated_screening_risk", "moderate": "some_features_present", "low": "few_features_present"}
FLAG_CODES = {"BAND_CERTAIN_EARLY", "FIRST_YEAR_CYCLES_NORMAL", "LOG_AND_ANSWER_DISAGREE", "CYCLE_ANSWER_FROM_LOG", "BAND_NOT_SETTLED", "AGE_MISSING",
              "AGE_OUTSIDE_TRAINING", "PAUSED", "INVALID_INPUT"}
LIMITATION = "Screening hint from self-reported answers, not a diagnosis; built on a hospital sample."


class CoordinatorResult(BaseModel):
    submodule: Literal["PCOS"] = "PCOS"
    assessment: Literal["elevated_screening_risk", "some_features_present", "few_features_present",
                        "insufficient_answers", "paused", "error"]
    risk_band: Optional[Literal["low", "moderate", "higher"]] = None        # PCOS only; risk, not confidence
    confidence_label: Optional[Literal["low", "moderate", "high"]] = None
    contributing_factors: List[str] = Field(default_factory=list)
    flags: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str
    generated_at: str
    source: Dict[str, Any] = Field(default_factory=dict)


def to_coordinator_format(envelope: Dict[str, Any]) -> Dict[str, Any]:
    status = envelope["status"]
    r = envelope.get("result") or {}
    codes = [w["code"] for w in envelope.get("warnings", [])]
    if status == "success":
        assessment = ASSESSMENT_BY_BAND[r["risk_band"]]
    else:
        assessment = {"insufficient_data": "insufficient_answers", "paused": "paused", "error": "error"}[status]
    out = CoordinatorResult(
        assessment=assessment,
        risk_band=r.get("risk_band") if status == "success" else None,
        confidence_label=r.get("confidence_label") if status == "success" else None,
        contributing_factors=r.get("main_reasons_raising", []) if status == "success" else [],
        flags=[c.lower() for c in codes if c in FLAG_CODES],
        recommendations=["seek_professional_evaluation_pcos"] if r.get("suggest_doctor") else [],
        limitations=[LIMITATION] if status == "success" else [],
        details={} if status == "paused" else {k: r.get(k) for k in (
            "main_reasons_raising", "main_reasons_lowering", "unanswered", "irregular_cycles_source")},
        timestamp=envelope["generated_at"][:10], generated_at=envelope["generated_at"],
        source={"feature": envelope.get("feature"), "model_version": r.get("model_version"),
                "envelope_version": envelope.get("version"), "contract_version": CONTRACT_VERSION},
    )
    return out.model_dump(mode="json")
