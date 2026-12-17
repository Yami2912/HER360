"""
HER360 Finance Module: Coordinator Adapter (DRAFT v0.1)

Maps Finance module outputs (scheme eligibility & relevance recommendations,
document evidence readiness evaluation, and deduplicated preparation plan)
into the shared HER360 Coordinator contract (`coordinator-draft-0.1`).
Pure mapping & privacy filtering; no ML or business logic.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "coordinator-draft-0.1"

KNOWN_FLAGS = {
    "ELIGIBLE_SCHEMES_FOUND",
    "DOCUMENT_REVIEW_REQUIRED",
    "MISSING_CRITICAL_DOCUMENTS",
    "EXPIRED_OR_CONFLICTING_DOCS",
    "BUDGET_CONSTRAINT_DETECTED",
    "TIGHT_TIMELINE_DETECTED",
    "MATERNITY_FINANCE_PLANNING_ACTIVE",
    "UPSKILLING_FUNDING_NEEDED",
    "INVALID_INPUT",
}

FINANCE_LIMITATION = (
    "Informational financial readiness, scheme screening, and preparation planning only; "
    "does not guarantee official scheme approval, subsidy release, loan sanction, or "
    "certified legal/tax/financial advice."
)


class CoordinatorResult(BaseModel):
    submodule: Literal["Finance"] = "Finance"
    assessment: Literal[
        "finance_ready",
        "readiness_action_required",
        "verification_needed",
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


def _classify_budget_band(available_budget: Optional[float]) -> str:
    if available_budget is None:
        return "unknown"
    if available_budget <= 500:
        return "0_to_500_inr"
    if available_budget <= 2000:
        return "501_to_2000_inr"
    if available_budget <= 10000:
        return "2001_to_10000_inr"
    return "above_10000_inr"


def from_career(career_result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Extract coarse non-sensitive Career signals permitted for Finance consumption.
    Strictly ignores raw transcript/video text or personal notes.
    """
    if not career_result or career_result.get("assessment") in {"paused", "insufficient_data", "error"}:
        return {
            "paused": bool(career_result and career_result.get("assessment") == "paused"),
            "maternity_leave_planning_needed": False,
            "upskilling_active": False,
            "free_track_preferred": False,
            "reentry_stage": None,
        }

    flags = {str(f).lower() for f in (career_result.get("flags") or [])}
    return {
        "paused": False,
        "maternity_leave_planning_needed": "maternity_rights_triggered" in flags,
        "upskilling_active": "high_skill_gap" in flags,
        "free_track_preferred": "free_upskill_track_active" in flags,
        "reentry_stage": career_result.get("assessment"),
    }


def to_coordinator_format(
    recommendations_result: Optional[Dict[str, Any]] = None,
    readiness_result: Optional[Dict[str, Any]] = None,
    plan_result: Optional[Dict[str, Any]] = None,
    career_context: Optional[Dict[str, Any]] = None,
    is_paused: bool = False,
    status: Optional[str] = None,
    generated_at: Optional[str] = None,
    model_version: str = "finance-v1",
) -> Dict[str, Any]:
    """Convert Finance module outputs into the shared 11-field Coordinator dictionary."""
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
                "feature": "finance",
                "model_version": model_version,
                "contract_version": CONTRACT_VERSION,
            },
        ).model_dump(mode="json")

    rec_data = recommendations_result or {}
    readiness_data = readiness_result or {}
    plan_data = plan_result or readiness_data.get("preparation_plan") or {}
    career_signals = from_career(career_context)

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
            limitations=[FINANCE_LIMITATION],
            details={},
            timestamp=ts,
            generated_at=gen_at,
            source={
                "feature": "finance",
                "model_version": model_version,
                "contract_version": CONTRACT_VERSION,
            },
        ).model_dump(mode="json")

    if status == "insufficient_data" or (not rec_data and not readiness_data and not plan_data):
        return CoordinatorResult(
            assessment="insufficient_data",
            confidence_label=None,
            contributing_factors=[],
            flags=[],
            recommendations=[],
            limitations=[FINANCE_LIMITATION],
            details={},
            timestamp=ts,
            generated_at=gen_at,
            source={
                "feature": "finance",
                "model_version": model_version,
                "contract_version": CONTRACT_VERSION,
            },
        ).model_dump(mode="json")

    # Feature 1: Scheme Eligibility & Relevance Recommendations
    eligible_items = rec_data.get("eligible") or rec_data.get("recommendations") or []
    verification_items = rec_data.get("verification") or []
    if eligible_items or verification_items or rec_data:
        factors.append("scheme_eligibility_and_relevance_ranking")
        top_eligible = eligible_items[0] if eligible_items else {}
        details["eligible_scheme_count"] = len(eligible_items)
        details["verification_scheme_count"] = len(verification_items)
        if top_eligible:
            details["top_scheme_id"] = top_eligible.get("opportunity_id") or top_eligible.get("id")
            details["top_scheme_name"] = top_eligible.get("name") or top_eligible.get("title")
            if top_eligible.get("relevance_score") is not None:
                top_score = max(0.0, min(1.0, float(top_eligible["relevance_score"])))
                scores.append(top_score)
                details["top_relevance_score"] = round(top_score, 4)

        if eligible_items:
            _add_flag(flags, "ELIGIBLE_SCHEMES_FOUND")
            recs.append("finance_review_eligible_schemes")
        elif verification_items:
            _add_flag(flags, "DOCUMENT_REVIEW_REQUIRED")
            recs.append("finance_complete_scheme_verification")

    # Feature 2: Document Intelligence & Evidence Readiness
    if readiness_data:
        factors.append("document_evidence_readiness_matching")
        readiness_pct = float(readiness_data.get("readiness_percentage", 0.0))
        supported_count = int(readiness_data.get("supported_count", 0))
        total_reqs = int(readiness_data.get("total_requirements", 0))
        req_items = readiness_data.get("requirement_items") or []

        scores.append(max(0.0, min(1.0, readiness_pct / 100.0)))
        details["readiness_percentage"] = readiness_pct
        details["supported_requirements"] = supported_count
        details["total_requirements"] = total_reqs

        statuses = {str(i.get("match_status") or "").lower() for i in req_items}
        if "missing" in statuses:
            _add_flag(flags, "MISSING_CRITICAL_DOCUMENTS")
            recs.append("finance_upload_missing_documents")
        if "expired" in statuses or "inconsistent" in statuses:
            _add_flag(flags, "EXPIRED_OR_CONFLICTING_DOCS")
            recs.append("finance_reconcile_or_renew_documents")
        if "needs_review" in statuses or readiness_data.get("overall_readiness_status") == "needs_manual_verification":
            _add_flag(flags, "DOCUMENT_REVIEW_REQUIRED")
            recs.append("finance_verify_flagged_documents")

    # Feature 3: Preparation Plan & Constraints
    if plan_data:
        factors.append("cross_opportunity_preparation_planner")
        est_days = plan_data.get("total_estimated_days")
        est_cost = plan_data.get("total_estimated_cost")
        avail_days = plan_data.get("available_days")
        avail_budget = plan_data.get("available_budget")

        if est_days is not None:
            details["estimated_prep_days"] = est_days
        if est_cost is not None:
            details["estimated_prep_cost_inr"] = est_cost
        details["upskilling_budget_band_inr"] = _classify_budget_band(
            float(avail_budget) if avail_budget is not None else None
        )

        if avail_budget is not None and est_cost is not None and float(est_cost) > float(avail_budget):
            _add_flag(flags, "BUDGET_CONSTRAINT_DETECTED")
            recs.append("finance_prioritize_low_cost_documents")

        if avail_days is not None and est_days is not None and float(est_days) > float(avail_days):
            _add_flag(flags, "TIGHT_TIMELINE_DETECTED")
            recs.append("finance_fast_track_shared_requirements")

    # Cross-module Career signals (coarse flags only)
    if career_signals.get("maternity_leave_planning_needed"):
        _add_flag(flags, "MATERNITY_FINANCE_PLANNING_ACTIVE")
        recs.append("finance_maternity_cashflow_planner")
        details["maternity_finance_planning_active"] = True

    if career_signals.get("upskilling_active") and not career_signals.get("free_track_preferred"):
        _add_flag(flags, "UPSKILLING_FUNDING_NEEDED")
        recs.append("finance_explore_education_or_skill_aid")
        details["upskilling_funding_needed"] = True

    # Resolve assessment
    blocking_flags = {"missing_critical_documents", "expired_or_conflicting_docs", "budget_constraint_detected"}
    review_flags = {"document_review_required"}

    if set(flags) & blocking_flags:
        resolved_assessment = "readiness_action_required"
    elif set(flags) & review_flags:
        resolved_assessment = "verification_needed"
    else:
        resolved_assessment = "finance_ready"

    out = CoordinatorResult(
        assessment=resolved_assessment,
        confidence_label=_derive_confidence(scores),
        contributing_factors=factors,
        flags=flags,
        recommendations=list(dict.fromkeys(recs)),
        limitations=[FINANCE_LIMITATION],
        details=details,
        timestamp=ts,
        generated_at=gen_at,
        source={
            "feature": "finance",
            "model_version": model_version,
            "contract_version": CONTRACT_VERSION,
        },
    )
    return out.model_dump(mode="json")


def to_career_inputs(coordinator_result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Minimal Finance signals Career is allowed to consume: coarse budget constraint
    and upskilling budget band only—no exact bank balance or transaction lists.
    """
    if not coordinator_result or coordinator_result.get("assessment") in {"paused", "insufficient_data", "error"}:
        return {
            "paused": bool(coordinator_result and coordinator_result.get("assessment") == "paused"),
            "budget_constrained": False,
            "upskilling_budget_band_inr": "unknown",
        }

    flags = {str(f).lower() for f in (coordinator_result.get("flags") or [])}
    details = coordinator_result.get("details") or {}
    budget_constrained = ("budget_constraint_detected" in flags) or (
        details.get("upskilling_budget_band_inr") == "0_to_500_inr"
    )

    return {
        "paused": False,
        "budget_constrained": budget_constrained,
        "upskilling_budget_band_inr": details.get("upskilling_budget_band_inr", "unknown"),
    }
	