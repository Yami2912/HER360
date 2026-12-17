from evidence_matcher import MatchEvaluationResult
from models_evidence_matching import SchemeRequirement
from preparation_planner import build_cross_opportunity_plan


def test_deduplicates_shared_requirement_across_opportunities():
    reqs = [
        SchemeRequirement(
            id=1,
            opportunity_id=3,
            requirement_code="REQ_PAN",
            requirement_type="identity",
            description="PAN required",
            mandatory=True,
            accepted_doc_types=["pan_card"],
            source_reference="NBCFDC Guidelines",
        ),
        SchemeRequirement(
            id=2,
            opportunity_id=10,
            requirement_code="REQ_PAN",
            requirement_type="identity",
            description="PAN required",
            mandatory=True,
            accepted_doc_types=["pan_card"],
            source_reference="MUDRA Guidelines",
        ),
    ]
    matches = [
        MatchEvaluationResult(1, "REQ_PAN", 3, None, "missing", "Missing", {}),
        MatchEvaluationResult(2, "REQ_PAN", 10, None, "missing", "Missing", {}),
    ]

    plan = build_cross_opportunity_plan(reqs, matches, opportunity_ids=[3, 10])
    assert len(plan.tasks) == 1
    assert plan.duplicate_actions_avoided == 1
    assert plan.tasks[0].target_opportunity_ids == [3, 10]


def test_respects_dependencies_and_budget_constraint():
    reqs = [
        SchemeRequirement(
            id=1,
            opportunity_id=11,
            requirement_code="REQ_BIZ",
            requirement_type="business",
            description="Business proof",
            mandatory=True,
            accepted_doc_types=["business_registration"],
        ),
        SchemeRequirement(
            id=2,
            opportunity_id=11,
            requirement_code="REQ_PAN",
            requirement_type="identity",
            description="PAN card",
            mandatory=True,
            accepted_doc_types=["pan_card"],
        ),
    ]
    matches = [
        MatchEvaluationResult(1, "REQ_BIZ", 11, None, "missing", "Missing", {}),
        MatchEvaluationResult(2, "REQ_PAN", 11, None, "missing", "Missing", {}),
    ]

    # Budget of 100 fits identity_pan (cost 0) but cannot fit business_proof (cost 500)
    plan = build_cross_opportunity_plan(
        reqs,
        matches,
        opportunity_ids=[11],
        available_days=30,
        available_budget=100.0,
    )
    assert [t.action_key for t in plan.tasks] == ["identity_pan", "business_proof"]
    assert plan.tasks[0].included_in_constraints is True
    assert plan.tasks[1].included_in_constraints is False
    assert plan.within_constraints is False
    assert plan.total_estimated_cost == 0.0