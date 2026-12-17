"""
HER360 Safety: adapters (DRAFT v0.1, same contract as Healthcare's adapters).

1. to_coordinator_format(): Safety envelope -> the Coordinator's common result format.
2. to_career_inputs() / to_finance_inputs() / to_healthcare_inputs(): the coarse safety_context other modules read.

Privacy rules:
- Only three coarse fields ever leave Safety: commute_risk, recent_safety_event, support_mode.
  Never location, audio, times, contacts, or what happened.
- Paused user -> nothing is passed on and no reason is given.
- Healthcare's mental-health `urgent_safety_indicator_present` (self-harm risk) is NOT a Safety emergency:
  it routes to crisis support in Healthcare, never to Safety's SOS / contact alerts. Safety does not read it.
- Career's `workplace_harassment_support_active` may be read by Safety's reporting feature (F5) to offer the
  right channel (SHe-Box / Internal Committee); it never triggers an SOS.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.1"

ASSESSMENT_BY_STATUS = {"success": "available", "insufficient_data": "insufficient_data", "paused": "paused", "error": "error"}
FLAG_CODES = {"MODEL_NOT_LOADED", "AUDIO_OFF", "AUDIO_UNREADABLE", "SHORT_AUDIO", "DETECTOR_NOT_PROOF",
              "COMMUTE_RISK_PENDING", "NEEDS_EXPERT_REVIEW", "PAUSED", "WALK_NOT_FOUND", "EMERGENCY_NUMBER_BLOCKED"}
LIMITATIONS = {
    "safety_audio": "Sound detection was trained on acted or film screams; it can miss danger and raise false alarms.",
    "safety_walk": "Alerts depend on the phone having signal; with no signal at all, nothing can be sent.",
    "safety_image_abuse_help": "Draft guidance, pending legal review.",
}
# what each feature may pass to the Coordinator (never raw scores, links or locations)
DETAIL_KEYS = {
    "safety_walk": ("state",),
    "safety_sos": ("state", "contacts_notified"),
    "safety_audio": ("would_alert", "model_version", "budget_per_hour"),
    "safety_context": ("commute_risk", "recent_safety_event", "support_mode"),
}


class CoordinatorResult(BaseModel):
    submodule: Literal["Safety"] = "Safety"
    feature: str
    assessment: Literal["available", "insufficient_data", "paused", "error"]
    contributing_factors: List[str] = Field(default_factory=list)
    flags: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)   # template keys only
    limitations: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str
    generated_at: str
    source: Dict[str, Any] = Field(default_factory=dict)


def to_coordinator_format(envelope: Dict[str, Any]) -> Dict[str, Any]:
    status, feature = envelope["status"], envelope.get("feature", "safety")
    paused = status == "paused"
    r = envelope.get("result") or {}
    codes = [w["code"] for w in envelope.get("warnings", [])]
    recs: List[str] = []
    if feature == "safety_context" and r.get("support_mode"):
        recs.append("offer_gentle_check_in")                     # key into the reviewed template library
    out = CoordinatorResult(
        feature=feature, assessment=ASSESSMENT_BY_STATUS[status],
        contributing_factors=[] if paused else [feature],
        flags=[] if paused else [c.lower() for c in codes if c in FLAG_CODES],
        recommendations=[] if paused else recs,
        limitations=[LIMITATIONS[feature]] if (feature in LIMITATIONS and status == "success") else [],
        details={} if paused else {k: r.get(k) for k in DETAIL_KEYS.get(feature, ()) if k in r},
        timestamp=envelope["generated_at"][:10], generated_at=envelope["generated_at"],
        source={"feature": feature, "envelope_version": envelope.get("version"), "contract_version": CONTRACT_VERSION},
    )
    return out.model_dump(mode="json")


def _context(envelope: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if envelope.get("feature") != "safety_context" or envelope["status"] != "success":
        return None
    r = envelope.get("result") or {}
    return {"commute_risk": r.get("commute_risk", "unknown"), "recent_safety_event": bool(r.get("recent_safety_event")),
            "support_mode": bool(r.get("support_mode"))}


def to_career_inputs(envelope: Dict[str, Any]) -> Dict[str, Any]:
    """Career may prefer daytime or remote roles when commute_risk is high, and slow its pace in support_mode."""
    c = _context(envelope)
    return {} if c is None else {"safety_commute_risk": c["commute_risk"], "safety_support_mode": c["support_mode"]}


def to_finance_inputs(envelope: Dict[str, Any]) -> Dict[str, Any]:
    """Finance may surface an emergency-fund check after a recent safety event."""
    c = _context(envelope)
    return {} if c is None else {"safety_recent_event": c["recent_safety_event"]}


def to_healthcare_inputs(envelope: Dict[str, Any]) -> Dict[str, Any]:
    """Healthcare's mental-health submodule may offer support after a recent safety event."""
    c = _context(envelope)
    return {} if c is None else {"safety_recent_event": c["recent_safety_event"]}
