"""
HER360 Career Module: Coordinator Adapter (DRAFT v0.1)

Maps Feature A (Career Recommender), Feature B (Workplace Rights RAG), and
Feature C (Multimodal Interview Coach) outputs into the shared HER360 Coordinator
contract (`coordinator-draft-0.1`). Pure mapping & privacy filtering — no ML/business logic.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.1"

KNOWN_FLAGS = {
    "HIGH_SKILL_GAP",
    "PACE_CAPPED_BY_STRESS",
    "FREE_UPSKILL_TRACK_ACTIVE",
    "MATERNITY_RIGHTS_TRIGGERED",
    "POSH_SUPPORT_TRIGGERED",
    "LEGAL_QUERY_ABSTAINED",
    "PAPER_VS_CAMERA_GAP_HIGH",
    "LOW_EYE_CONTACT_DETECTED",
    "VOCAL_HESITATION_DETECTED",
    "INVALID_INPUT",
}

CAREER_LIMITATION = (
    "Career guidance, statutory awareness, and video delivery feedback are informational coaching "
    "signals only; not legal advice or clinical/psychological evaluation."
)


class CoordinatorResult(BaseModel):
    submodule: Literal["Career"] = "Career"
    assessment: Literal[
        "reentry_ready",
        "reentry_support_needed",
        "workplace_rights_guided",
        "paused",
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


def _derive_confidence(scores_0_to_1: List[float]) -> Optional[Literal["low", "moderate", "high"]]:
    if not scores_0_to_1:
        return None
    avg = sum(scores_0_to_1) / len(scores_0_to_1)
    if avg >= 0.75:
        return "high"
    if avg >= 0.50:
        return "moderate"
    return "low"


def _add_flag(flags: List[str], code: str) -> None:
    upper = str(code).upper()
    lower = upper.lower()
    if upper in KNOWN_FLAGS and lower not in flags:
        flags.append(lower)


def to_coordinator_format(
    *,
    feature_a_result: Optional[Dict[str, Any]] = None,
    feature_b_result: Optional[Dict[str, Any]] = None,
    feature_c_result: Optional[Dict[str, Any]] = None,
    is_paused: bool = False,
    status: Optional[str] = None,
    generated_at: Optional[str] = None,
    model_version: str = "career-v2",
) -> Dict[str, Any]:
    """Convert Career module outputs into the shared 11-field Coordinator dictionary."""
    gen_at = generated_at or _now_iso()
    ts = gen_at[:10] if len(gen_at) >= 10 else _now_iso()[:10]

    # Privacy rule: paused user emits nothing and discloses no reason
    if is_paused:
        return CoordinatorResult(
            assessment="paused",
            confidence_label=None,
            contributing_factors=[],
            flags=[],
            recommendations=[],
            limitations=[],
            details={},
            timestamp=ts,
            generated_at=gen_at,
            source={
                "feature": "career",
                "model_version": model_version,
                "contract_version": CONTRACT_VERSION,
            },
        ).model_dump(mode="json")

    feat_a = feature_a_result or {}
    feat_b = feature_b_result or {}
    feat_c = feature_c_result or {}

    flags: List[str] = []
    factors: List[str] = []
    recs: List[str] = []
    details: Dict[str, Any] = {}
    scores: List[float] = []

    if status == "error":
        _add_flag(flags, "INVALID_INPUT")
        return CoordinatorResult(
            assessment="error",
            confidence_label=None,
            contributing_factors=[],
            flags=flags,
            recommendations=[],
            limitations=[CAREER_LIMITATION],
            details={},
            timestamp=ts,
            generated_at=gen_at,
            source={
                "feature": "career",
                "model_version": model_version,
                "contract_version": CONTRACT_VERSION,
            },
        ).model_dump(mode="json")

    if status == "insufficient_data" or (not feat_a and not feat_b and not feat_c):
        return CoordinatorResult(
            assessment="insufficient_data",
            confidence_label=None,
            contributing_factors=[],
            flags=[],
            recommendations=[],
            limitations=[CAREER_LIMITATION],
            details={},
            timestamp=ts,
            generated_at=gen_at,
            source={
                "feature": "career",
                "model_version": model_version,
                "contract_version": CONTRACT_VERSION,
            },
        ).model_dump(mode="json")

    # --- Feature A: Hybrid Career Recommender ---
    recommendations_list = feat_a.get("recommendations") or []
    synergy = feat_a.get("synergy") or {}
    if recommendations_list:
        top = recommendations_list[0]
        hybrid_score = float(top.get("hybrid_score", 0.0))
        skill_gaps = top.get("priority_skill_gaps") or []
        hot_tech = top.get("top_hot_tech_to_learn") or []
        scores.append(hybrid_score)

        factors.append("onet_hybrid_role_matching")
        details["top_role_code"] = top.get("onet_soc_code")
        details["top_role_title"] = top.get("title")
        details["hybrid_score"] = round(hybrid_score, 4)
        details["priority_skill_gap_count"] = len(skill_gaps)
        details["effective_weekly_hours"] = synergy.get("effective_weekly_hours")

        if len(skill_gaps) >= 3 or len(hot_tech) >= 3:
            _add_flag(flags, "HIGH_SKILL_GAP")
            recs.append("career_phase2_upskill_roadmap")
        else:
            recs.append("career_phase1_resume_refresh")

        eff_hours = synergy.get("effective_weekly_hours")
        if eff_hours is not None and eff_hours <= 5:
            _add_flag(flags, "PACE_CAPPED_BY_STRESS")
            recs.append("career_gentle_study_pace")

        if synergy.get("free_track_recommended"):
            _add_flag(flags, "FREE_UPSKILL_TRACK_ACTIVE")
            recs.append("career_nptel_swayam_free_track")

    # --- Feature B: Workplace Rights RAG (India) ---
    if feat_b:
        rights_status = feat_b.get("status")
        conf = float(feat_b.get("confidence_score", 0.0))
        citations = feat_b.get("citations") or []
        doc_ids = [c.get("doc_id") for c in citations if c.get("doc_id")]

        factors.append("indian_statutory_rag_retrieval")
        details["rights_status"] = rights_status
        details["rights_doc_ids"] = doc_ids

        if rights_status == "ABSTAINED":
            _add_flag(flags, "LEGAL_QUERY_ABSTAINED")
            recs.append("career_refer_indiacode_portal")
        else:
            scores.append(conf)
            joined_ids = " ".join(doc_ids).upper()
            if "SSC_" in joined_ids or "MATERNITY" in joined_ids:
                _add_flag(flags, "MATERNITY_RIGHTS_TRIGGERED")
                recs.append("finance_maternity_cashflow_planner")
            if "POSH_" in joined_ids or "SHEBOX" in joined_ids:
                _add_flag(flags, "POSH_SUPPORT_TRIGGERED")
                recs.append("career_shebox_official_portal")

    # --- Feature C: Multimodal Video Interview Coach ---
    if feat_c:
        on_paper = float(feat_c.get("on_paper_skill_score_pct", 0.0))
        on_camera = float(feat_c.get("on_camera_delivery_score_pct", 0.0))
        gap_pct = float(feat_c.get("paper_vs_camera_gap_pct", 0.0))
        vis = feat_c.get("visual_metrics") or {}
        aud = feat_c.get("audio_and_fluency_metrics") or {}

        scores.append(min(1.0, on_camera / 100.0))
        factors.append("multimodal_audio_visual_delivery")
        details["on_paper_skill_score_pct"] = on_paper
        details["on_camera_delivery_score_pct"] = on_camera
        details["paper_vs_camera_gap_pct"] = gap_pct

        if gap_pct >= 15.0:
            _add_flag(flags, "PAPER_VS_CAMERA_GAP_HIGH")
            recs.append("career_mock_interview_practice")
        if float(vis.get("eye_contact_pct", 100.0)) < 70.0:
            _add_flag(flags, "LOW_EYE_CONTACT_DETECTED")
            recs.append("career_video_coaching_gaze")
        if float(aud.get("vocal_confidence_score", 100.0)) < 65.0 or int(aud.get("hesitation_pauses", 0)) >= 3:
            _add_flag(flags, "VOCAL_HESITATION_DETECTED")
            recs.append("career_video_coaching_voice")

    if "paper_vs_camera_gap_high" in flags or "high_skill_gap" in flags:
        resolved_assessment = "reentry_support_needed"
    elif recommendations_list or feat_c:
        resolved_assessment = "reentry_ready"
    else:
        resolved_assessment = "workplace_rights_guided"

    out = CoordinatorResult(
        assessment=resolved_assessment,
        confidence_label=_derive_confidence(scores),
        contributing_factors=factors,
        flags=flags,
        recommendations=list(dict.fromkeys(recs)),
        limitations=[CAREER_LIMITATION],
        details=details,
        timestamp=ts,
        generated_at=gen_at,
        source={
            "feature": "career",
            "model_version": model_version,
            "contract_version": CONTRACT_VERSION,
        },
    )
    return out.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Cross-Module Outgoing Helpers (Coarse Signals Permitted for Sibling Modules)
# ---------------------------------------------------------------------------

def to_finance_inputs(coordinator_result: Dict[str, Any]) -> Dict[str, Any]:
    """Minimal Career signals Finance is allowed to consume."""
    if not coordinator_result or coordinator_result.get("assessment") in {"paused", "insufficient_data", "error"}:
        return {"paused": coordinator_result.get("assessment") == "paused"}

    flags = set(coordinator_result.get("flags") or [])
    return {
        "paused": False,
        "upskilling_active": "high_skill_gap" in flags,
        "free_track_preferred": "free_upskill_track_active" in flags,
        "maternity_leave_planning_needed": "maternity_rights_triggered" in flags,
        "reentry_stage": coordinator_result.get("assessment"),
    }


def to_healthcare_inputs(coordinator_result: Dict[str, Any]) -> Dict[str, Any]:
    """Minimal Career signals Healthcare is allowed to consume."""
    if not coordinator_result or coordinator_result.get("assessment") in {"paused", "insufficient_data", "error"}:
        return {"paused": coordinator_result.get("assessment") == "paused"}

    flags = set(coordinator_result.get("flags") or [])
    hours = (coordinator_result.get("details") or {}).get("effective_weekly_hours")
    if hours is None:
        workload_band = "unknown"
    elif hours <= 5:
        workload_band = "low"
    elif hours <= 10:
        workload_band = "moderate"
    else:
        workload_band = "high"

    return {
        "paused": False,
        "career_workload_band": workload_band,
        "interview_hesitation_signal": "vocal_hesitation_detected" in flags,
        "workplace_harassment_support_active": "posh_support_triggered" in flags,
    }


# ---------------------------------------------------------------------------
# Incoming Helper for Career's Existing synergy.py (Consumes Healthcare Outputs)
# ---------------------------------------------------------------------------

def from_healthcare(healthcare_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Extracts ONLY coarse non-sensitive signals from Healthcare Coordinator outputs
    (Mental Health, Menstrual, PCOS, Fertility) to feed Career's CrossModuleContext.
    Strictly ignores raw emotion labels, concern text, and clinical details.
    """
    high_stress = False
    health_load_elevated = False
    cycle_irregular = False

    mh_high_stress_flags = {
        "high_stress_or_functional_impact",
        "urgent_safety_indicator_present",
        "worsening_trajectory",
        "persisting_support_need",
        "persistent_duration_14d_plus",
    }
    mh_elevated_assessments = {
        "urgent_support_recommended",
        "elevated_support_recommended",
    }

    for item in healthcare_results or []:
        if not item or item.get("assessment") in {"paused", "insufficient_data", "error"}:
            continue

        flags = {str(f).lower() for f in (item.get("flags") or [])}
        assessment = str(item.get("assessment") or "").lower()

        if (flags & mh_high_stress_flags) or (assessment in mh_elevated_assessments):
            high_stress = True
        if "short_sleep_duration" in flags or "physical_symptom_medical_check_advised" in flags:
            health_load_elevated = True
        if any("irregular" in f for f in flags):
            cycle_irregular = True

    return {
        "stress_level": "high" if (high_stress or health_load_elevated) else "normal",
        "high_stress": high_stress,
        "health_load_elevated": health_load_elevated,
        "cycle_irregular": cycle_irregular,
    }