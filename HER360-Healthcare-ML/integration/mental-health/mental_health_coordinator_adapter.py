"""
HER360 Mental Health: Coordinator Adapter (DRAFT v0.1)

Maps Mental Health NLP, severity/safety assessment, support plan, and check-in/feedback
outputs into the Coordinator's common result format used across HER360 submodules.
Non-diagnostic screening/support layer only; never makes a psychiatric diagnosis.
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.1"
IST_OFFSET_HOURS = 5.5

ASSESSMENT_BY_PRIORITY_OR_STATUS = {
    "urgent_safety_concern": "urgent_support_recommended",
    "high": "elevated_support_recommended",
    "moderate": "moderate_support_available",
    "low": "wellbeing_checkin_recorded",
    "insufficient_data": "insufficient_data",
    "error": "error",
}

KNOWN_FLAGS = {
    "URGENT_SAFETY_INDICATOR_PRESENT",
    "PHYSICAL_SYMPTOM_MEDICAL_CHECK_ADVISED",
    "HIGH_STRESS_OR_FUNCTIONAL_IMPACT",
    "PERSISTENT_DURATION_14D_PLUS",
    "SHORT_SLEEP_DURATION",
    "WORSENING_TRAJECTORY",
    "PERSISTING_SUPPORT_NEED",
    "REJECTED_INTERVENTIONS_PRESENT",
    "LOW_CONFIDENCE_TEXT_SIGNAL",
    "INVALID_INPUT",
}

NON_CLINICAL_LIMITATION = (
    "Non-clinical screening and wellbeing support summary only; not a medical or psychiatric diagnosis."
)


class CoordinatorResult(BaseModel):
    submodule: Literal["Mental Health"] = "Mental Health"
    assessment: Literal[
        "wellbeing_checkin_recorded",
        "moderate_support_available",
        "elevated_support_recommended",
        "urgent_support_recommended",
        "insufficient_data",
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


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _derive_confidence(
    nlp_result: Dict[str, Any],
    has_assessment: bool,
    has_plan: bool,
) -> Optional[Literal["low", "moderate", "high"]]:
    top_emotions = nlp_result.get("top_emotions") or []
    top_score = float(top_emotions[0]["score"]) if top_emotions and "score" in top_emotions[0] else None

    if not nlp_result.get("primary_emotion") and not has_assessment and not has_plan:
        return None
    if top_score is not None:
        if top_score >= 0.55 and has_assessment:
            return "high"
        if top_score >= 0.28:
            return "moderate"
        return "low"
    return "moderate" if (has_assessment or has_plan) else "low"


def to_coordinator_format(
    *,
    nlp_result: Optional[Dict[str, Any]] = None,
    assessment: Optional[Dict[str, Any]] = None,
    plan: Optional[Dict[str, Any]] = None,
    summary_bundle: Optional[Dict[str, Any]] = None,
    status: Optional[str] = None,
    generated_at: Optional[str] = None,
    model_version: str = "mh-v1",
) -> Dict[str, Any]:
    """Convert Mental Health outputs into the shared Coordinator result dictionary."""
    nlp = nlp_result or {}
    sev = assessment or {}
    pln = plan or {}
    bundle = summary_bundle or {}

    gen_at = generated_at or pln.get("generated_at") or _now_iso()
    ts = gen_at[:10] if len(gen_at) >= 10 else _now_iso()[:10]

    if status in {"error", "insufficient_data"}:
        resolved_status = status
    elif sev.get("tier") == "urgent_safety_concern" or pln.get("support_priority") == "urgent":
        resolved_status = "urgent_safety_concern"
    else:
        priority = str(pln.get("support_priority") or sev.get("tier") or "low").lower()
        if "high" in priority or "elevated" in priority:
            resolved_status = "high"
        elif "moderate" in priority:
            resolved_status = "moderate"
        elif not nlp and not sev and not pln and not bundle:
            resolved_status = "insufficient_data"
        else:
            resolved_status = "low"

    raw_signals = list(sev.get("signals") or [])
    flags: List[str] = []
    for sig in raw_signals:
        code = str(sig).upper()
        if code in KNOWN_FLAGS and code.lower() not in flags:
            flags.append(code.lower())

    top_emotions = nlp.get("top_emotions") or []
    if nlp.get("primary_emotion") and top_emotions and float(top_emotions[0].get("score", 1.0)) < 0.28:
        if "low_confidence_text_signal" not in flags:
            flags.append("low_confidence_text_signal")

    fb_adj = bundle.get("feedback_adjustment") or {}
    if fb_adj.get("persisting_support_need") and "persisting_support_need" not in flags:
        flags.append("persisting_support_need")
    if int(fb_adj.get("rejected_count") or 0) > 0 and "rejected_interventions_present" not in flags:
        flags.append("rejected_interventions_present")
    if status == "error" and "invalid_input" not in flags:
        flags.append("invalid_input")

    factors: List[str] = []
    if nlp.get("primary_emotion") or nlp.get("primary_concern"):
        factors.append("check_in_text_signals")
    if sev:
        factors.append("severity_and_safety_screening")
    if bundle.get("mood_trend") or bundle.get("feedback_adjustment"):
        factors.append("checkin_history_and_feedback")

    recs: List[str] = []
    if resolved_status == "urgent_safety_concern":
        recs.append("urgent_helpline_and_professional_support")
    elif "persisting_support_need" in flags:
        recs.append("adjust_plan_and_offer_professional_support_if_needed")
    elif "rejected_interventions_present" in flags:
        recs.append("offer_shorter_or_alternative_intervention_type")
    elif pln.get("mode"):
        recs.append("continue_guided_wellbeing_support")

    confidence = None if resolved_status in {"error", "insufficient_data"} else _derive_confidence(
        nlp, has_assessment=bool(sev), has_plan=bool(pln)
    )

    details = {
        "primary_emotion": pln.get("detected_emotion") or nlp.get("primary_emotion"),
        "primary_concern": pln.get("detected_concern") or nlp.get("primary_concern"),
        "severity_tier": sev.get("tier") or pln.get("support_priority"),
        "support_mode": pln.get("mode"),
        "urgent_safety": bool(resolved_status == "urgent_safety_concern" or sev.get("tier") == "urgent_safety_concern"),
        "next_action": fb_adj.get("next_action"),
    }

    out = CoordinatorResult(
        assessment=ASSESSMENT_BY_PRIORITY_OR_STATUS[resolved_status],
        confidence_label=confidence,
        contributing_factors=factors,
        flags=flags,
        recommendations=recs,
        limitations=[NON_CLINICAL_LIMITATION],
        details=details,
        timestamp=ts,
        generated_at=gen_at,
        source={
            "feature": "mental_health",
            "model_version": model_version,
            "contract_version": CONTRACT_VERSION,
        },
    )
    return out.model_dump(mode="json")
