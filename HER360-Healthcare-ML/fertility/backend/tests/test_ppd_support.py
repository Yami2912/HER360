from app.services.postpartum.scoring_and_safety import evaluate_screening, score_epds_item
from app.services.postpartum.support_engine import PostpartumSupportService, rank_support_modules


def test_epds_scoring_and_missing_item_handling():
    assert score_epds_item(1, 2) == 2
    assert score_epds_item(3, 0) == 3
    assert score_epds_item(4, None) is None

    partial = evaluate_screening(user_id="m1", raw_answers={1: 1, 2: 1})
    assert partial.total_score is None
    assert partial.answered_count == 2
    assert partial.risk_tier == "low_or_routine"


def test_self_harm_item_triggers_immediate_escalation_even_with_low_total():
    answers = {i: 0 for i in range(1, 10)}
    answers[10] = 2
    assessment = evaluate_screening(user_id="m2", raw_answers=answers)
    assert assessment.self_harm_flag is True
    assert assessment.requires_immediate_escalation is True
    assert assessment.risk_tier == "urgent_safety_escalation"
    assert len(assessment.helplines) > 0

    svc = PostpartumSupportService()
    plan = svc.build_support_plan(user_id="m2", assessment=assessment, concern_text="feeling overwhelmed")
    assert plan["mode"] == "urgent_safety_escalation"
    assert plan["self_care_plan"] == []
    assert plan["professional_care_recommended"] is True


def test_personalised_support_matching_feedback_and_partner_privacy():
    matches = rank_support_modules("I feel exhausted and cannot get enough rest", top_k=2)
    assert len(matches) == 2
    assert matches[0]["id"] == "PPD-SUP-REST"

    # Raw 1 on items 1-9 and raw 3 on item 10 (reverse-scored 3 - 3 = 0 -> no self-harm flag)
    answers = {i: 1 for i in range(1, 10)}
    answers[10] = 3
    assessment = evaluate_screening(user_id="m3", raw_answers=answers)
    assert assessment.self_harm_flag is False
    assert assessment.total_score is not None and assessment.total_score >= 10

    svc = PostpartumSupportService()
    svc.log_wellbeing(user_id="m3", mood_label="tired", sleep_quality="poor", fatigue_level="high", concern_note="need rest")
    plan = svc.build_support_plan(user_id="m3", assessment=assessment, concern_text="need rest", sleep_quality="poor")
    assert plan["mode"] == "guided_support_plan"
    assert plan["professional_care_recommended"] is True
    assert plan["partner_shared"] is False

    fb = svc.record_feedback(user_id="m3", helpful=False, adjust_plan=True)
    assert fb["next_action"] == "simplify_next_plan"

    private_view = svc.partner_view(user_id="m3", explicit_partner_consent_granted=False)
    assert private_view["shared"] is False
    assert private_view["reason"] == "ppd_permission_not_granted"
