from flask import Blueprint, jsonify, request

from evidence_matcher import match_profile_requirements
from extensions import db
from models import Opportunity, WomanProfile
from models_documents import UploadedDocument
from models_evidence_matching import RequirementEvidenceMatch, SchemeRequirement
from models_planner import PreparationPlan, PreparationTask
from preparation_planner import build_cross_opportunity_plan
from readiness_report import build_explainable_readiness_report

readiness_bp = Blueprint("readiness", __name__, url_prefix="/api")


def _parse_opportunity_ids(raw_ids) -> list[int] | None:
    if raw_ids is None:
        return None
    if isinstance(raw_ids, str):
        parts = [p.strip() for p in raw_ids.split(",") if p.strip()]
        return [int(p) for p in parts] if parts else None
    if isinstance(raw_ids, list):
        return [int(x) for x in raw_ids]
    raise ValueError("opportunity_ids must be a list of integers or comma-separated string")


@readiness_bp.post("/profiles/<int:profile_id>/readiness/evaluate")
def evaluate_profile_readiness(profile_id: int):
    profile = db.session.get(WomanProfile, profile_id)
    if not profile:
        return jsonify({"error": "Profile not found"}), 404

    payload = request.get_json(silent=True) or {}
    try:
        opp_ids = _parse_opportunity_ids(payload.get("opportunity_ids"))
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    available_days = payload.get("available_days")
    available_budget = payload.get("available_budget")
    persist_matches = bool(payload.get("persist_matches", True))
    persist_plan = bool(payload.get("persist_plan", True))

    req_query = SchemeRequirement.query
    if opp_ids:
        req_query = req_query.filter(SchemeRequirement.opportunity_id.in_(opp_ids))
    requirements = req_query.order_by(SchemeRequirement.id).all()

    documents = (
        UploadedDocument.query.filter_by(profile_id=profile_id)
        .order_by(UploadedDocument.id.desc())
        .all()
    )

    matches = match_profile_requirements(profile_id, requirements, documents)

    if persist_matches:
        # Replace prior persisted matches for the evaluated scope so repeated runs stay clean
        del_query = RequirementEvidenceMatch.query.filter_by(profile_id=profile_id)
        if opp_ids:
            del_query = del_query.filter(RequirementEvidenceMatch.opportunity_id.in_(opp_ids))
        del_query.delete(synchronize_session=False)

        for m in matches:
            db.session.add(
                RequirementEvidenceMatch(
                    profile_id=profile_id,
                    opportunity_id=m.opportunity_id,
                    requirement_id=m.requirement_id,
                    document_id=m.document_id,
                    match_status=m.match_status,
                    reason=m.reason,
                    details=m.details,
                )
            )

    plan = build_cross_opportunity_plan(
        requirements=requirements,
        matches=matches,
        opportunity_ids=opp_ids,
        available_days=available_days,
        available_budget=available_budget,
    )

    plan_id = None
    if persist_plan:
        plan_row = PreparationPlan(
            profile_id=profile_id,
            opportunity_ids=plan.opportunity_ids,
            available_days=available_days,
            available_budget=available_budget,
            planner_strategy=plan.planner_strategy,
            total_estimated_days=plan.total_estimated_days,
            total_estimated_cost=plan.total_estimated_cost,
            duplicate_actions_avoided=plan.duplicate_actions_avoided,
            within_constraints=plan.within_constraints,
            summary_notes=plan.summary_notes,
        )
        db.session.add(plan_row)
        db.session.flush()
        plan_id = plan_row.id

        for t in plan.tasks:
            db.session.add(
                PreparationTask(
                    plan_id=plan_id,
                    sequence_order=t.sequence_order,
                    action_key=t.action_key,
                    action_type=t.action_type,
                    title=t.title,
                    target_opportunity_ids=t.target_opportunity_ids,
                    addressed_requirement_codes=t.addressed_requirement_codes,
                    depends_on_action_keys=t.depends_on_action_keys,
                    estimated_days=t.estimated_days,
                    estimated_cost=t.estimated_cost,
                    evidence_reusable=t.evidence_reusable,
                    included_in_constraints=t.included_in_constraints,
                    reason=t.reason,
                    source_references=t.source_references,
                )
            )

    db.session.commit()

    opp_rows = Opportunity.query.filter_by(active=True).all()
    eligibility_map = {o.id: (o.details or {}).get("eligibility_capture_status", "unreviewed") for o in opp_rows}

    report = build_explainable_readiness_report(
        profile_id=profile_id,
        requirements=requirements,
        matches=matches,
        plan=plan,
        eligibility_by_opportunity=eligibility_map,
    )

    return jsonify(
        {
            "plan_id": plan_id,
            "profile_id": report.profile_id,
            "opportunity_ids": report.opportunity_ids,
            "overall_readiness_status": report.overall_readiness_status,
            "total_requirements": report.total_requirements,
            "supported_count": report.supported_count,
            "actionable_count": report.actionable_count,
            "readiness_percentage": report.readiness_percentage,
            "requirement_items": [item.__dict__ for item in report.requirement_items],
            "preparation_plan": report.preparation_plan,
            "manual_verification_warnings": report.manual_verification_warnings,
            "disclaimer": report.disclaimer,
        }
    ), 200


@readiness_bp.get("/profiles/<int:profile_id>/readiness-report")
def get_profile_readiness_report(profile_id: int):
    profile = db.session.get(WomanProfile, profile_id)
    if not profile:
        return jsonify({"error": "Profile not found"}), 404

    try:
        opp_ids = _parse_opportunity_ids(request.args.get("opportunity_ids"))
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    req_query = SchemeRequirement.query
    if opp_ids:
        req_query = req_query.filter(SchemeRequirement.opportunity_id.in_(opp_ids))
    requirements = req_query.order_by(SchemeRequirement.id).all()

    documents = (
        UploadedDocument.query.filter_by(profile_id=profile_id)
        .order_by(UploadedDocument.id.desc())
        .all()
    )

    matches = match_profile_requirements(profile_id, requirements, documents)
    plan = build_cross_opportunity_plan(requirements=requirements, matches=matches, opportunity_ids=opp_ids)

    return jsonify(
        {
            "profile_id": profile_id,
            "opportunity_ids": plan.opportunity_ids,
            "overall_readiness_status": build_explainable_readiness_report(
                profile_id, requirements, matches, plan
            ).overall_readiness_status,
            "report": build_explainable_readiness_report(
                profile_id, requirements, matches, plan
            ).__dict__,
        }
    ), 200