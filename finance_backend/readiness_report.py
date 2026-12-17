from dataclasses import dataclass, field
from typing import Any

from evidence_matcher import MatchEvaluationResult
from models_evidence_matching import SchemeRequirement
from preparation_planner import PreparationPlanResult


NON_APPROVAL_DISCLAIMER = (
    "Informational readiness assessment only. A supported requirement or preliminary "
    "eligibility match does not guarantee official scheme approval, subsidy release, "
    "or loan sanction by any government authority or financial institution."
)


@dataclass
class RequirementExplanationItem:
    requirement_id: int
    requirement_code: str
    requirement_type: str
    opportunity_id: int
    mandatory: bool
    match_status: str
    document_id: int | None
    reason: str
    what_to_change: str
    source_reference: str | None
    requires_manual_review: bool
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExplainableReadinessReport:
    profile_id: int
    opportunity_ids: list[int]
    overall_readiness_status: str  # ready_for_review | action_required | needs_manual_verification
    total_requirements: int
    supported_count: int
    actionable_count: int
    readiness_percentage: float
    requirement_items: list[RequirementExplanationItem]
    preparation_plan: dict[str, Any]
    manual_verification_warnings: list[str]
    disclaimer: str = NON_APPROVAL_DISCLAIMER


def _build_counterfactual_guidance(
    req: SchemeRequirement,
    match: MatchEvaluationResult,
) -> str:
    accepted = list((req.accepted_doc_types or []) + (req.alternative_doc_types or []))
    accepted_text = ", ".join(accepted) if accepted else "an officially accepted supporting document"

    if match.match_status == "supported":
        return "No change needed unless official details or validity dates change before submission."
    if match.match_status == "missing":
        return f"Upload a valid document matching [{accepted_text}] with required fields clearly readable."
    if match.match_status == "expired":
        return f"Renew or replace the expired document with a currently valid [{accepted_text}] record."
    if match.match_status == "inconsistent":
        return "Reconcile conflicting values across uploaded documents and re-verify the authoritative record."
    return "Complete manual verification of low-confidence fields, pending flags, or ambiguous rule conditions."


def build_explainable_readiness_report(
    profile_id: int,
    requirements: list[SchemeRequirement],
    matches: list[MatchEvaluationResult],
    plan: PreparationPlanResult,
    eligibility_by_opportunity: dict[int, str] | None = None,
) -> ExplainableReadinessReport:
    eligibility_by_opportunity = eligibility_by_opportunity or {}
    req_by_id = {r.id: r for r in requirements}

    filtered_matches = [
        m for m in matches if not plan.opportunity_ids or m.opportunity_id in plan.opportunity_ids
    ]

    items: list[RequirementExplanationItem] = []
    warnings: list[str] = []
    supported_count = 0

    for m in filtered_matches:
        req = req_by_id.get(m.requirement_id)
        if not req:
            continue

        if m.match_status == "supported":
            supported_count += 1

        needs_manual = m.match_status in {"needs_review", "inconsistent", "expired"} or (
            req.confidence_status != "confirmed"
        )
        if needs_manual:
            warnings.append(
                f"Opportunity {m.opportunity_id} / {m.requirement_code}: status '{m.match_status}' requires verification."
            )

        opp_elig = eligibility_by_opportunity.get(m.opportunity_id)
        reason = m.reason
        if opp_elig:
            reason = f"{reason} (Base eligibility status for opportunity {m.opportunity_id}: {opp_elig}.)"

        items.append(
            RequirementExplanationItem(
                requirement_id=req.id,
                requirement_code=req.requirement_code,
                requirement_type=req.requirement_type,
                opportunity_id=req.opportunity_id,
                mandatory=bool(req.mandatory),
                match_status=m.match_status,
                document_id=m.document_id,
                reason=reason,
                what_to_change=_build_counterfactual_guidance(req, m),
                source_reference=req.source_reference,
                requires_manual_review=needs_manual,
                details=m.details or {},
            )
        )

    total = len(items)
    actionable = total - supported_count
    pct = round((supported_count / total) * 100.0, 1) if total > 0 else 0.0

    if total > 0 and actionable == 0 and not warnings:
        overall_status = "ready_for_review"
    elif any(i.match_status in {"needs_review", "inconsistent"} for i in items) or warnings:
        overall_status = "needs_manual_verification"
    else:
        overall_status = "action_required"

    plan_dict = {
        "planner_strategy": plan.planner_strategy,
        "opportunity_ids": plan.opportunity_ids,
        "total_estimated_days": plan.total_estimated_days,
        "total_estimated_cost": plan.total_estimated_cost,
        "duplicate_actions_avoided": plan.duplicate_actions_avoided,
        "within_constraints": plan.within_constraints,
        "summary_notes": plan.summary_notes,
        "tasks": [
            {
                "sequence_order": t.sequence_order,
                "action_key": t.action_key,
                "action_type": t.action_type,
                "title": t.title,
                "target_opportunity_ids": t.target_opportunity_ids,
                "addressed_requirement_codes": t.addressed_requirement_codes,
                "depends_on_action_keys": t.depends_on_action_keys,
                "estimated_days": t.estimated_days,
                "estimated_cost": t.estimated_cost,
                "evidence_reusable": t.evidence_reusable,
                "included_in_constraints": t.included_in_constraints,
                "reason": t.reason,
                "source_references": t.source_references,
            }
            for t in plan.tasks
        ],
    }

    return ExplainableReadinessReport(
        profile_id=profile_id,
        opportunity_ids=plan.opportunity_ids,
        overall_readiness_status=overall_status,
        total_requirements=total,
        supported_count=supported_count,
        actionable_count=actionable,
        readiness_percentage=pct,
        requirement_items=items,
        preparation_plan=plan_dict,
        manual_verification_warnings=sorted(set(warnings)),
    )