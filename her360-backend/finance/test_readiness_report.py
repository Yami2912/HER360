from evidence_matcher import MatchEvaluationResult
from models_evidence_matching import SchemeRequirement
from preparation_planner import build_cross_opportunity_plan
from readiness_report import NON_APPROVAL_DISCLAIMER, build_explainable_readiness_report


def test_readiness_report_combines_matches_plan_and_warnings():
    reqs = [
        SchemeRequirement(
            id=1,
            opportunity_id=3,
            requirement_code="REQ_PAN",
            requirement_type="identity",
            description="PAN card",
            mandatory=True,
            accepted_doc_types=["pan_card"],
            source_reference="NBCFDC Guidelines",
            confidence_status="confirmed",
        ),
        SchemeRequirement(
            id=2,
            opportunity_id=3,
            requirement_code="REQ_INCOME",
            requirement_type="income",
            description="Income certificate",
            mandatory=True,
            accepted_doc_types=["income_certificate"],
            source_reference="Tehsildar Rules",
            confidence_status="confirmed",
        ),
    ]
    matches = [
        MatchEvaluationResult(1, "REQ_PAN", 3, 50, "supported", "Matched PAN", {}),
        MatchEvaluationResult(2, "REQ_INCOME", 3, None, "missing", "No income cert uploaded", {}),
    ]
    plan = build_cross_opportunity_plan(reqs, matches, opportunity_ids=[3])

    report = build_explainable_readiness_report(
        profile_id=99,
        requirements=reqs,
        matches=matches,
        plan=plan,
        eligibility_by_opportunity={3: "needs_verification"},
    )

    assert report.profile_id == 99
    assert report.total_requirements == 2
    assert report.supported_count == 1
    assert report.actionable_count == 1
    assert report.readiness_percentage == 50.0
    assert report.overall_readiness_status == "action_required"
    assert report.disclaimer == NON_APPROVAL_DISCLAIMER
    assert len(report.preparation_plan["tasks"]) == 1
    assert "income_certificate" in report.requirement_items[1].what_to_change